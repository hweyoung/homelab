# 백업 수동 실습: 명령어로 먼저, Ansible은 나중에

`backup_host` role을 바로 실행하지 않고, bastion에서 같은 일을 명령어로 한 번씩 해 본다. 각 단계가
무엇을 하는지 확인한 뒤 7단계에서 Ansible task로 옮긴다. 클러스터 쪽 리소스(2·4단계)는 Argo CD로
적용한다.

```text
[클러스터 안]                                    [infra-bastion]
CNPG prod/dev ─ base backup·WAL ─┐
OpenBao CronJob ─ raft snapshot ─┼─> Garage backup-* (3일) ──tailnet garage-s3:3900──> rclone sync ──> /backup/mirror/<bucket>
common-prod/dev (앱 이미지) ──────┘                                                     └─> restic backup ──> /backup/restic (7일, dev 3일)
```

| 단계 | 어디서 | 방식 |
| --- | --- | --- |
| 1. 도구 설치 (restic, rclone) | bastion | 명령어 |
| 2. CNPG·OpenBao·Garage 백업 구성 | 클러스터 | Garage·OpenBao는 명령어, 나머지는 Argo CD |
| 3. 백업 파일 확인 | 클러스터 | 명령어 |
| 4. bastion이 Garage에 닿는 길 (Tailscale) | tailnet 정책 + 클러스터 | 정책은 관리 콘솔, Service는 Argo CD |
| 5. restic 수동 백업 | bastion | 명령어 |
| 6. restic 수동 복원 | bastion + 클러스터 | 명령어 |
| 7. Ansible로 옮기기 | 로컬 | `make backup` |

관련 문서: [Ansible 자동화 구성](bastion-backup.md), [OpenBao와 ESO](../gitops/openbao-eso.md),
[Garage README](../../gitops/platform/garage/README.md).

> 비밀 값(Garage secret key, restic 비밀번호, OpenBao 토큰)은 화면 기록이 남지 않는 별도 터미널에서
> 다룬다. 명령줄 인자로 넘기지 않고 파일(`chmod 600`)이나 `read -rs`로 받는다.

## 0. restic은 어떻게 동작하나

restic은 **로컬 파일 트리**를 저장소(repository)에 스냅샷으로 저장하는 도구다. S3 bucket을 직접
읽지는 못한다. 그래서 rclone이 Garage bucket을 bastion 디스크(`/backup/mirror`)로 먼저 내려받고,
restic은 그 디렉터리를 백업한다.

### 저장소 구조

```text
/backup/restic/
├── config        # 저장소 ID, 버전(v2 = 압축 지원), chunker 다항식
├── keys/         # 비밀번호로 감싼 master key (비밀번호 -> scrypt -> master key 복호화)
├── data/         # pack 파일: 암호화된 blob 묶음 (실제 데이터)
├── index/        # 어떤 blob이 어느 pack에 있는지
├── snapshots/    # 스냅샷 1개 = 파일 1개 (시각, host, paths, tags, 최상위 tree ID)
└── locks/        # 동시 실행 잠금
```

### `restic backup` 한 번에 일어나는 일

1. 대상 디렉터리를 훑고, 직전 스냅샷(parent)과 크기·수정 시각이 같은 파일은 다시 읽지 않는다.
2. 바뀐 파일은 **내용 기준 분할(Content Defined Chunking, Rabin fingerprint)**로 자른다.
   512 KiB 미만 파일은 자르지 않고, 조각은 512 KiB ~ 8 MiB, 평균 1 MiB를 목표로 한다.
3. 조각마다 SHA-256으로 ID를 만든다. index에 이미 있는 ID면 저장하지 않는다(**중복 제거**).
4. 새 조각은 zstd로 압축하고 AES-256-CTR + Poly1305-AES로 암호화해 pack 파일로 묶는다.
5. 디렉터리 구조는 tree blob으로, 마지막에 스냅샷 파일 1개가 최상위 tree를 가리킨다.

그래서 매일 전체를 백업해도 **바뀐 조각만** 늘어난다. 단, CNPG가 이미 gzip으로 압축한 base
backup은 내용이 조금만 달라도 압축 결과 전체가 바뀌므로 중복 제거가 잘 되지 않는다. WAL 파일은
이름이 매번 새로워 원래 중복이 없다.

### 지우기: forget과 prune은 다르다

| 명령 | 하는 일 |
| --- | --- |
| `restic forget --keep-daily 7` | 정책 밖의 **스냅샷 파일만** 지운다. 데이터는 그대로 남는다 |
| `restic prune` | 어떤 스냅샷도 참조하지 않는 blob을 찾아 pack을 다시 쓰거나 지운다 (실제 공간 회수) |
| `restic check` | 저장소 구조 검사. `--read-data-subset=10%`이면 데이터 10%를 실제로 읽어 검사 |

`forget`은 기본으로 **host + paths**가 같은 스냅샷끼리 묶어 정책을 적용한다. bucket마다 경로가
다르므로(`/backup/mirror/<bucket>`) bucket별로 따로 7일(dev 3일)이 계산된다. `--tag`를 붙이면 그
bucket 스냅샷만 대상으로 한다.

### 주의할 점

- 비밀번호를 잃으면 저장소 전체를 복구할 수 없다. Bitwarden에 보관한다 (R0).
- `/backup/mirror`는 암호화되지 않은 평문 사본이고, 디스크를 저장소와 반씩 나눠 쓴다.

## 1. bastion에 도구 설치

bastion(Rocky Linux)에서 root 셸로 진행한다.

```bash
sudo -i
dnf install -y epel-release
dnf install -y restic rclone
restic version
rclone version
```

kubectl은 설치하지 않는다. bastion은 Kubernetes API를 쓰지 않고 tailnet으로 Garage S3에만 닿는다(4단계).
bastion은 Tailscale playbook으로 이미 tailnet에 연결되어 있어야 한다.

```bash
tailscale status --peers=false   # 로그인 상태
tailscale ip -4                  # bastion의 tailnet IP (4-1 정책에 쓴다)
```

### 1-1. 백업 전용 디스크 붙이기 (`/backup`)

`/backup`은 루트 디스크가 아니라 bastion에 따로 붙인 디스크(scsi1, 50G)를 쓴다. 백업이 늘어도 루트
파일시스템이 차지 않고, 디스크만 떼어 다른 VM에 붙일 수도 있다. 같은 NVMe thin pool을 VM들과 나눠 쓰는
한계(L9)는 그대로다.

크기 근거: bastion이 가져오는 것은 모두 Garage bucket이고 Garage 데이터 PVC가 20Gi다. 평문 mirror는 20G를
넘지 않고, restic 저장소는 중복 제거·압축이 있어 mirror와 비슷하거나 작다. 최악 약 45G라 50G로 잡았다.
xfs는 늘리기만 되고 줄일 수 없으므로 작게 시작해 필요할 때 늘린다.

Proxmox 노드에서 풀 여유 공간을 먼저 본다.

```bash
pvesm status
```

Proxmox UI: `infra-bastion` -> Hardware -> Add -> Hard Disk (VM이 켜져 있어도 된다)

| 항목 | 값 |
| --- | --- |
| Bus/Device | SCSI 1 (`scsi1`) |
| Storage | VM 디스크와 같은 풀 (Terraform `var.storage`) |
| Disk size | 50 |
| Discard | 켬 (지운 공간을 thin pool에 돌려준다) |
| Backup | 끔 (Proxmox vzdump에 백업 디스크를 넣지 않는다) |

bastion에서 새 디스크를 확인한다. 크기가 50G이고 FSTYPE·MOUNTPOINT가 비어 있는 것이 새 디스크다.
`sda`(루트 40G)는 건드리지 않는다.

```bash
lsblk -f -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT
ls -l /dev/disk/by-id/ | grep sdb      # scsi-0QEMU_QEMU_HARDDISK_drive-scsi1 -> ../../sdb
```

포맷하고 마운트한다. xfs 라벨은 12자까지라 `hl-backup`을 쓴다(Ansible `storage.yml`과 같은 값).
fstab에는 이름이 바뀔 수 있는 `/dev/sdb` 대신 by-id 경로를 넣는다.

```bash
mkfs.xfs -L hl-backup /dev/sdb
echo "/dev/disk/by-id/scsi-0QEMU_QEMU_HARDDISK_drive-scsi1 /backup xfs nofail,noatime 0 0" >> /etc/fstab
systemctl daemon-reload
install -d -m 700 /backup
mount /backup
install -d -m 700 /backup/mirror /etc/homelab-backup
lsblk -f /dev/sdb && df -h /backup && ls -ld /backup /backup/mirror
```

`nofail`이라 디스크가 없어도 부팅은 멈추지 않는다. 재부팅 뒤 `findmnt /backup`으로 다시 붙는지 확인한다.

- `Invalid superblock magic number`로 마운트가 실패하면 포맷이 안 된 것이다. `mkfs.xfs`가 오류를 냈는지
  (라벨 13자 이상이면 `Invalid value ... for -L option`) 확인한다.
- 디스크를 늘릴 때: Proxmox에서 Disk Action -> Resize, bastion에서 `xfs_growfs /backup`.

Terraform: bastion은 Terraform VM이므로 디스크를 코드에도 기록한다. `main.tf`의 `dynamic "disk"`(scsi1)와
`variables.tf`의 `backup_disks = { "infra-bastion" = "50G" }`가 그것이다. 로컬 `variables.tf`는 Git 밖 파일이라
`variables.tf.example`의 `backup_disks` 블록을 직접 옮겨 넣는다(없으면 plan이 `undeclared input variable`).

`main.tf`는 `lifecycle.ignore_changes`에 `disk`를 둔다. telmate provider가 디스크 목록 순서(ide2·scsi0)
차이를 VM 4대 모두의 변경으로 잡고, UI로 붙인 scsi1을 state에 읽어 오지 않기 때문이다. 위 설정은 VM을
새로 만들 때만 쓰인다. 단, bastion의 다른 값을 바꿔 apply하면 scsi1이 분리될 수 있으므로
[기존 VM 설정 변경](../terraform/README.md#기존-vm-설정-변경) 절차를 따른다. 기존 디스크의 Discard·Backup·크기는
Proxmox UI 값이 기준이다. `terraform plan`은 `No changes`가 정상이다.

## 2. 클러스터에 백업 구성 (CNPG, OpenBao, Garage)

### 2-1. Garage bucket과 key (명령어)

Garage는 bucket·key를 CRD로 관리하지 않으므로 관리자 kubeconfig가 있는 곳에서 `garage` CLI로 만든다.
`key create`는 secret key를 화면에 출력하므로 별도 터미널에서 실행하고 바로 OpenBao에 넣는다(2-2).

```bash
G="kubectl -n garage exec deploy/garage -- /garage"

$G bucket create backup-postgres-prod
$G bucket create backup-postgres-dev
$G bucket create backup-openbao

# 쓰기 key: 쓰는 쪽마다 하나, 자기 bucket만 (--write에는 삭제도 포함 -> 3일 정리에 필요)
$G key create cnpg-backup-prod
$G key create cnpg-backup-dev
$G key create openbao-backup
$G bucket allow --read --write --key cnpg-backup-prod backup-postgres-prod
$G bucket allow --read --write --key cnpg-backup-dev  backup-postgres-dev
$G bucket allow --read --write --key openbao-backup   backup-openbao

# bastion 읽기 전용 key: 가져올 bucket 전부
$G key create backup-bastion
for b in backup-postgres-prod backup-postgres-dev backup-openbao common-prod common-dev; do
  $G bucket allow --read --key backup-bastion "$b"
done

$G bucket info backup-postgres-prod   # 허용된 key 목록 확인
```

`--key`에 이름 대신 key ID(`GK...`)를 넣어도 된다.

### 2-2. key를 OpenBao에 저장, 읽기 권한 연결 (명령어)

[OpenBao와 ESO](../gitops/openbao-eso.md)와 같은 방식이다. 값은 대화형으로 넣는다. root 토큰은 쓰지 않고
`platform-admin` OIDC로 로그인한다 ([접근 제어](../gitops/access-control.md)).

```bash
export BAO_ADDR=https://openbao.okbear.dev   # tailnet 연결 상태
bao login -method=oidc role=platform-admin   # 브라우저에서 Dex 로그인, 토큰 8시간
```

```bash
# 값은 프롬프트에 붙여 넣는다 (명령줄 기록에 남지 않게)
read -rsp 'access key id: ' AK; echo; read -rsp 'secret key: ' SK; echo
bao kv put -mount=secret platform/backup/postgres-prod access-key-id="$AK" secret-access-key="$SK"
unset AK SK
# postgres-dev, openbao도 같은 방법으로 (각자의 쓰기 key)

bao policy write postgres-backup-prod - <<'EOF'
path "secret/data/platform/backup/postgres-prod" { capabilities = ["read"] }
EOF
bao write auth/kubernetes/role/postgres-backup-prod \
  bound_service_account_names=eso-cnpg-backup-prod \
  bound_service_account_namespaces=postgres-prod \
  audience=openbao token_policies=postgres-backup-prod token_ttl=1h token_max_ttl=4h
# dev: prod -> dev

bao policy write openbao-backup-garage - <<'EOF'
path "secret/data/platform/backup/openbao" { capabilities = ["read"] }
EOF
bao write auth/kubernetes/role/openbao-backup-garage \
  bound_service_account_names=eso-openbao-backup \
  bound_service_account_namespaces=openbao \
  audience=openbao token_policies=openbao-backup-garage token_ttl=1h token_max_ttl=4h

# CronJob이 snapshot만 받을 수 있는 권한
bao policy write openbao-snapshot - <<'EOF'
path "sys/storage/raft/snapshot" { capabilities = ["read"] }
EOF
bao write auth/kubernetes/role/openbao-snapshot \
  bound_service_account_names=openbao-snapshot \
  bound_service_account_namespaces=openbao \
  audience=openbao token_policies=openbao-snapshot token_ttl=10m token_max_ttl=30m
```

bastion용 `backup-bastion` key는 클러스터에서 쓰지 않으므로 OpenBao 대신 Bitwarden에 보관하고
5단계에서 bastion에만 넣는다.

### 2-3. Argo CD로 적용 (PR merge)

| 파일 | 만드는 것 |
| --- | --- |
| `gitops/clusters/homelab/root-app/values.yaml` | Application `platform-plugin-barman-cloud`(wave -13), `platform-openbao-backup`(wave -11) |
| `gitops/platform/cloudnative-pg/plugin-barman-cloud-values.yaml` | plugin을 prod 워커에 배치 |
| `gitops/databases/postgres/overlays/{prod,dev}/backup.yaml` | ESO(SA·SecretStore·ExternalSecret), `ObjectStore`, `ScheduledBackup` |
| `gitops/databases/postgres/overlays/{prod,dev}/patch-cluster.yaml` | Cluster `spec.plugins` (WAL 보관 시작) |
| `gitops/platform/openbao/backup/` | ESO, ServiceAccount `openbao-snapshot`, CronJob `openbao-snapshot` |

알아 둘 점:

- **Cluster에 plugin을 붙이면 Pod가 다시 만들어진다** (sidecar 추가). instance가 1개라 잠깐 끊긴다.
  dev를 먼저 sync해 확인한 뒤 prod를 sync한다.
- `nameSuffix`는 `metadata.name`만 바꾼다. 그래서 `barmanObjectName: garage-backup-prod`,
  Secret 이름 `cnpg-backup-garage-prod`처럼 spec 안 참조에는 `-prod`/`-dev`를 직접 붙였다.
- `ScheduledBackup.schedule`은 초를 포함한 6자리이고 UTC 기준이다. `0 0 17 * * *` = 매일 02:00 KST
  (dev는 02:10). CronJob은 `timeZone: Asia/Seoul`이라 `30 2 * * *` = 02:30 KST.
- Garage 자체는 클러스터 안에 추가할 것이 없다. 앱 이미지 bucket(`common-*`)은 bastion이 그대로
  가져간다. Garage metadata(bucket·key 설정)는 백업하지 않고, 장애 시 2-1 명령으로 다시 만든다.

### 백업 단위: 무엇만 골라서 백업·복원할 수 있나

| 대상 | 백업 단위 | 복원 단위 | 일부만 되돌리려면 |
| --- | --- | --- | --- |
| CNPG | Cluster 전체 (물리 백업: base + WAL) | 새 Cluster 전체, 원하는 시각까지(PITR) | 새 Cluster로 복원 -> `pg_dump -t <table>` -> 원본에 넣기. DB·테이블 단위 백업은 이 방식으로 안 됨 |
| OpenBao | Raft 전체 (모든 Secret·policy·auth) | 전체 덮어쓰기만 | 임시 OpenBao에 복원·unseal -> `bao kv get`으로 필요한 경로만 꺼내 원본에 `put` |
| Garage 객체 | bucket 단위 (rclone sync) | 객체·폴더 단위 | `restic restore --include`나 `restic dump`로 파일만 꺼내 업로드 |
| restic | 실행마다 경로·tag 단위 (`--exclude`로 제외 가능) | 스냅샷 안 파일·폴더 단위 | `--include`/`--exclude`, `<snapshot>:<폴더>`, `dump`, `mount` |

## 3. 백업 파일 확인 (명령어)

```bash
# plugin
kubectl -n cnpg-system rollout status deploy/plugin-barman-cloud

# CNPG: 키·리소스·WAL 보관 상태
kubectl -n postgres-prod get externalsecret,objectstore,scheduledbackup,backup
kubectl -n postgres-prod get cluster postgres-prod \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status} {.message}{"\n"}{end}'
# ContinuousArchiving=True 이면 WAL이 Garage로 가고 있다

# 첫 base backup을 바로 만들어 보기 (Git 밖 임시 리소스, Argo CD가 추적하지 않음)
kubectl -n postgres-prod create -f - <<'EOF'
apiVersion: postgresql.cnpg.io/v1
kind: Backup
metadata:
  generateName: postgres-prod-manual-
spec:
  cluster:
    name: postgres-prod
  method: plugin
  pluginConfiguration:
    name: barman-cloud.cloudnative-pg.io
EOF
kubectl -n postgres-prod get backup -w      # PHASE가 completed가 될 때까지

# OpenBao: CronJob을 지금 한 번 실행
kubectl -n openbao create job --from=cronjob/openbao-snapshot openbao-snapshot-manual
kubectl -n openbao logs job/openbao-snapshot-manual -c snapshot
kubectl -n openbao logs job/openbao-snapshot-manual -c upload   # 마지막에 bucket 목록 출력
kubectl -n openbao delete job openbao-snapshot-manual

# Garage: bucket별 객체 수·크기
G="kubectl -n garage exec deploy/garage -- /garage"
$G bucket info backup-postgres-prod
$G bucket info backup-openbao
```

bucket 안 구조는 다음과 같다. 파일 목록은 5단계에서 bastion의 `rclone tree`로 직접 본다.

```text
backup-postgres-prod/
└── postgres-prod/                    # serverName (= Cluster 이름)
    ├── base/20261220T170000/         # base backup 1개 (backup.info, data.tar.gz)
    └── wals/0000000100000000/        # WAL 파일 (*.gz)
backup-openbao/
└── openbao-20261220T173000Z.snap
```

## 4. bastion이 Garage에 닿는 길 (Tailscale)

restic은 Kubernetes와 통신하지 않는다. 문제는 Garage S3(3900)가 ClusterIP라 클러스터 밖에서 닿지
않는다는 것이다. Tailscale Operator가 **3900만 담은 전용 Service**를 tailnet 기기 `garage-s3`로
노출하고, tailnet 정책으로 bastion만 그 포트에 닿게 한다.

```text
bastion ──WireGuard (같은 LAN이면 직접 연결)──> 프록시 Pod (prod 워커) ──> Garage Pod :3900
          └ 인터넷은 연결을 맺고 키를 교환할 때만 쓴다 (Tailscale 제어 서버)
```

| 막는 장치 | 막는 것 |
| --- | --- |
| 전용 Service (3900만) | web 3902, admin 3903(`/metrics` 무인증)은 tailnet에 나오지 않는다 |
| tailnet 정책 | bastion 말고 다른 tailnet 기기(노트북, 휴대폰, CI 노드)는 `garage-s3`에 닿지 못한다 |
| Garage key `backup-bastion` | 닿더라도 허용된 bucket을 읽기만 한다 |

### 4-1. tailnet 정책 (관리 콘솔, Service보다 먼저)

정책은 Git 밖, Tailscale 관리 콘솔의 Access controls에 있다. 다음 세 가지를 넣는다.

```jsonc
{
  "tagOwners": {
    // 프록시 기기에 붙일 태그. Operator(tag:k8s-operator)가 붙일 수 있어야 기기가 생긴다.
    "tag:garage-s3": ["tag:k8s-operator"]
  },
  "hosts": {
    "infra-bastion": "100.x.y.z"   // tailscale ip -4 결과
  },
  "grants": [
    // bastion -> garage-s3 의 S3 포트만
    { "src": ["infra-bastion"], "dst": ["tag:garage-s3"], "ip": ["tcp:3900"] }
  ]
}
```

- 정책이 `acls` 형식이면 같은 규칙을 `{"action": "accept", "src": ["infra-bastion"], "dst": ["tag:garage-s3:3900"]}`로 쓴다.
- **모든 기기를 서로 허용하는 규칙**(기본 정책의 `*` -> `*:*` 등)이 남아 있으면 위 제한은 의미가 없다.
  다른 규칙의 `dst`에 `tag:garage-s3`가 들어가지 않는지 확인한다.
- Machines 화면에서 `infra-bastion`의 **key expiry를 끈다**. 만료되면 어느 날 백업이 연결 실패로 멈춘다.

### 4-2. 전용 Service (Argo CD)

`gitops/platform/garage/s3-tailnet-service.yaml` (Garage Application에 포함):

| 항목 | 값 | 이유 |
| --- | --- | --- |
| `type` / `loadBalancerClass` | `LoadBalancer` / `tailscale` | Operator가 프록시 Pod를 만들고 tailnet 기기로 등록 (Traefik `homelab-gateway`와 같은 방식) |
| `tailscale.com/hostname` | `garage-s3` | tailnet 기기 이름 = bastion이 접속할 주소 |
| `tailscale.com/tags` | `tag:garage-s3` | 4-1 정책이 이 태그로 접근을 제한 |
| `ports` | `3900`만 | 기존 `garage` Service의 3902·3903은 넣지 않음 |

프록시 Pod는 Operator 기본 ProxyClass(`prod-worker`)로 prod 워커에 뜬다.

```bash
kubectl -n garage get svc garage-s3-tailnet     # EXTERNAL-IP에 100.x 주소
kubectl -n tailscale get pods                   # ts-garage-s3-tailnet-... Running
```

### 4-3. bastion에서 확인

```bash
tailscale status | grep garage-s3
tailscale ping garage-s3      # "via 192.168.x.x:..." = 직접 연결, "via DERP(...)" = 중계
curl -s -o /dev/null -w '%{http_code}\n' http://garage-s3:3900/   # 4xx면 S3가 응답한 것 (key 없는 요청은 거부)
curl -s -m 5 http://garage-s3:3903/metrics || echo "3903 닿지 않음 (정상)"
```

노트북 같은 다른 tailnet 기기에서 같은 `curl ...:3900`이 시간 초과로 끝나면 정책이 제대로 막고 있는 것이다.
`garage-s3`라는 이름이 풀리지 않으면 MagicDNS가 꺼진 것이다. `tailscale ip -4 garage-s3`의 주소나
`garage-s3.<tailnet>.ts.net`을 쓴다.

## 5. restic 수동 백업

### 5-1. 설정 파일

```bash
sudo -i
# restic 비밀번호 (Bitwarden에도 저장)
( umask 077; read -rsp 'restic password: ' p; echo; printf '%s\n' "$p" > /etc/homelab-backup/restic-password )

# rclone 리모트: backup-bastion 읽기 전용 key
umask 077
cat > /etc/homelab-backup/rclone.conf <<'EOF'
[garage]
type = s3
provider = Other
endpoint = http://garage-s3:3900
region = garage
force_path_style = true
no_check_bucket = true
access_key_id = CHANGE_ME
secret_access_key = CHANGE_ME
EOF
vi /etc/homelab-backup/rclone.conf   # CHANGE_ME 두 곳을 채운다

# 이 셸에서 쓸 환경 변수
export RESTIC_REPOSITORY=/backup/restic
export RESTIC_PASSWORD_FILE=/etc/homelab-backup/restic-password
export RCLONE_CONFIG=/etc/homelab-backup/rclone.conf

restic init        # 처음 한 번
```

### 5-2. Garage 연결 -> 내려받기 -> 스냅샷

```bash
rclone lsd garage:                                  # bucket 목록
rclone tree garage:backup-postgres-prod --level 3   # 3단계에서 본 구조 확인

B=backup-postgres-prod
rclone sync garage:$B /backup/mirror/$B --fast-list --stats-one-line --stats 0
restic backup /backup/mirror/$B --tag $B --host infra-bastion
restic snapshots --tag $B
```

같은 명령을 다시 실행하면 restic은 바뀐 파일만 읽고 `Added to the repository:`에 새 데이터 크기만
보여 준다. 중복 제거를 확인하는 방법이다.

### 5-3. 보관 정책, 정리, 검사

```bash
restic forget --tag backup-postgres-prod --keep-daily 7 --dry-run   # 지울 스냅샷 미리 보기
restic forget --tag backup-postgres-prod --keep-daily 7
restic forget --tag backup-postgres-dev  --keep-daily 3
restic prune
restic check --read-data-subset=10%
restic stats --mode raw-data    # 저장소가 실제로 쓰는 크기
df -h /backup
```

일부만 백업하려면 rclone 단계에서 거른다 (예: `--include "postgres-prod/base/**"`). restic에서는
`--exclude '*.tmp'`처럼 경로 패턴으로 뺀다.

## 6. restic 수동 복원

복원은 `/restore` 같은 빈 디렉터리에 한다. 원래 위치(`/backup/mirror`)에 덮어쓰지 않는다.

### 6-1. 스냅샷 안 보기

```bash
restic snapshots                                   # 전체 목록 (ID, 시각, tag, 경로)
restic ls latest --tag backup-openbao              # 최신 스냅샷의 파일 목록
restic find '*.snap'                               # 어느 스냅샷에 그 파일이 있나
restic diff <스냅샷ID1> <스냅샷ID2>                 # 두 스냅샷 사이 추가·삭제·변경 파일
```

### 6-2. 골라서 꺼내기

```bash
# bucket 전체: <스냅샷>:<폴더> 문법으로 앞 경로(/backup/mirror/...)를 떼고 꺼낸다
restic restore latest:/backup/mirror/backup-postgres-prod --tag backup-postgres-prod \
  --target /restore/backup-postgres-prod

# 일부 폴더만: --include (subfolder 기준 상대 경로)
restic restore latest:/backup/mirror/common-prod --tag common-prod \
  --include /images/2026 --target /restore/common-prod

# 파일 하나: dump는 표준 출력으로 내보낸다
restic dump latest --tag backup-openbao /backup/mirror/backup-openbao/<파일>.snap > /restore/openbao.snap

# 둘러보기: FUSE 마운트 (fuse 패키지 필요)
mkdir -p /mnt/restic && restic mount /mnt/restic    # 다른 터미널에서 /mnt/restic/snapshots/... 탐색
```

### 6-3. CNPG: 새 Cluster로 복원

dev 기준으로 실습했다 (2026-12-11, 데이터 10.5MiB, Cluster 생성 -> Ready 53초). prod는 namespace,
`serverName`, 크기(20Gi), nodeSelector·toleration(`prod`)만 바꾼다. Garage 원본 bucket이 아니라 bastion
restic 사본에서 꺼내 복원한다. "클러스터 밖 사본만으로 복구할 수 있다"를 확인하는 것이 목적이다.

복원 리소스는 Git에 넣지 않고 kubectl로 만든다. 비교가 끝나면 바로 지우고, 임시 bucket·key를 가리키기
때문이다. Argo CD는 Git에서 만든 리소스만 관리하므로 같은 namespace에 있어도 건드리지 않는다. 실제
장애 복구(운영 DB를 백업으로 다시 만드는 경우)는 남는 리소스이므로 Git으로 한다.

**확인용 데이터 (k8s-master).** base backup 뒤에 넣은 행이 복원본에 있으면 WAL 재생까지 된 것이다.
INSERT와 `pg_switch_wal()`은 반드시 따로 실행한다. `psql -c` 한 번에 넣으면 한 트랜잭션이 되어 COMMIT이
WAL 전환 뒤(아직 안 올라간 세그먼트)에 기록되고, 복원본에 행이 없다.

```bash
kubectl -n postgres-dev exec postgres-dev-1 -c postgres -- psql -U postgres -d homelab \
  -c "CREATE TABLE IF NOT EXISTS rehearsal(id serial, note text, at timestamptz default now())" \
  -c "INSERT INTO rehearsal(note) VALUES ('before-restore')"
kubectl -n postgres-dev exec postgres-dev-1 -c postgres -- psql -U postgres -Atc "SELECT pg_switch_wal();"
# 1분 뒤 bastion에서 5-2 명령으로 다시 가져온다 (rclone sync + restic backup)
```

**복원용 bucket과 임시 key (k8s-master).** bastion key는 읽기 전용이다. 임시 key에는 `--owner`를 주지 않는다.

```bash
G="kubectl -n garage exec deploy/garage -- /garage"
$G bucket create restore-postgres
$G key create restore-postgres            # 별도 터미널, 출력 공유 금지
$G bucket allow --read --write --key restore-postgres restore-postgres
```

**꺼내서 올리기 (bastion).** rclone.conf에 `[garage-restore]` 섹션(`[garage]`와 같은 설정, 위 key)을 추가한다.

```bash
B=backup-postgres-dev
install -d -m 700 /restore
restic restore latest:/backup/mirror/$B --tag $B --target /restore/$B
ls -t /restore/$B/postgres-dev/wals/*/ | head -3     # mirror의 최신 WAL과 같은지
rclone sync /restore/$B garage-restore:restore-postgres
rclone tree garage-restore:restore-postgres --level 3 # postgres-dev/base, wals
```

**복원 Cluster (k8s-master).** Secret은 파일로 만들고 바로 지운다.

```bash
( umask 077; read -rp 'Key ID: ' a; read -rsp 'Secret key: ' s; echo
  printf 'ACCESS_KEY_ID=%s\nACCESS_SECRET_KEY=%s\nREGION=garage\n' "$a" "$s" > /tmp/restore.env )
kubectl -n postgres-dev create secret generic restore-garage --from-env-file=/tmp/restore.env
rm -f /tmp/restore.env

kubectl -n postgres-dev apply -f - <<'EOF'
apiVersion: barmancloud.cnpg.io/v1
kind: ObjectStore
metadata:
  name: restore-store
spec:
  configuration:
    destinationPath: s3://restore-postgres/
    endpointURL: http://garage.garage.svc:3900
    s3Credentials:
      accessKeyId: { name: restore-garage, key: ACCESS_KEY_ID }
      secretAccessKey: { name: restore-garage, key: ACCESS_SECRET_KEY }
      region: { name: restore-garage, key: REGION }
    wal:
      compression: gzip
---
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: postgres-dev-restore
spec:
  instances: 1
  imageName: ghcr.io/cloudnative-pg/postgresql:18.4-standard-trixie
  storage:
    storageClass: local-path
    size: 10Gi
  bootstrap:
    recovery:
      source: origin
      # 시점 복구(R2)는 아래 주석을 풀고 base backup 완료 이후 시각을 넣는다
      # recoveryTarget:
      #   targetTime: "2026-12-21 10:00:00+09"
  externalClusters:
    - name: origin
      plugin:
        name: barman-cloud.cloudnative-pg.io
        parameters:
          barmanObjectName: restore-store
          serverName: postgres-dev
  affinity:
    nodeSelector:
      homelab.okbear.dev/environment: dev
    tolerations:
      - key: homelab.okbear.dev/environment
        operator: Equal
        value: dev
        effect: NoSchedule
EOF
kubectl -n postgres-dev get pods -w | grep restore     # full-recovery Job -> 인스턴스 Pod (한 번 재생성됨)
```

**비교와 소요 시간.** `pg_stat_user_tables.n_live_tup`은 복원되지 않는 통계라 0으로 보인다. `count(*)`로 비교한다.

```bash
for c in postgres-dev postgres-dev-restore; do echo -n "$c: "
  kubectl -n postgres-dev exec ${c}-1 -c postgres -- psql -U postgres -d homelab -Atc "SELECT count(*) FROM rehearsal"; done
kubectl -n postgres-dev get cluster postgres-dev-restore \
  -o jsonpath='{.metadata.creationTimestamp}{" -> "}{.status.conditions[?(@.type=="Ready")].lastTransitionTime}{"\n"}'
```

테이블 하나만 필요하면 복원본에서 `pg_dump -t`로 꺼낸다.

**정리.** PV는 Retain이라 Cluster를 지워도 `Released`로 남고, 워커 디스크의 디렉터리도 남는다.
CLAIM이 `postgres-dev/postgres-dev-restore-1`인 PV만 지운다.

```bash
kubectl -n postgres-dev delete cluster postgres-dev-restore
kubectl -n postgres-dev delete objectstore restore-store
kubectl -n postgres-dev delete secret restore-garage
kubectl get pv | grep postgres-dev-restore
kubectl get pv <pv> -o jsonpath='{.spec.nodeAffinity.required.nodeSelectorTerms[0].matchExpressions[0].values[0]} {.spec.hostPath.path}{.spec.local.path}{"\n"}'
kubectl delete pv <pv>                     # 그 노드에서 위 경로도 삭제

rclone delete garage-restore:restore-postgres --rmdirs   # purge는 bucket 삭제 단계에서 403 (owner 권한 없음)
$G bucket delete --yes restore-postgres
$G key delete --yes restore-postgres
rm -rf /restore/$B                         # bastion, rclone.conf의 [garage-restore] 섹션도 삭제
```

### 6-4. OpenBao: snapshot 복원

복원은 **OpenBao 전체를 snapshot 시점으로 덮어쓴다**. 그 뒤에 바뀐 Secret도 되돌아간다. 처음에는
실제 OpenBao가 아니라 R3 리허설 절차대로 진행하고, 경로 하나만 필요하면 임시 OpenBao에 복원해
`bao kv get`으로 꺼낸다.

```bash
# bastion -> k8s-master로 파일 복사 후, 관리자 쪽에서
kubectl -n openbao cp /restore/openbao.snap platform-openbao-0:/tmp/openbao.snap
kubectl -n openbao exec -it platform-openbao-0 -- sh
# Pod 안: 관리자 토큰으로 로그인 (별도 터미널). root 토큰은 평소에 두지 않으므로
#   - OIDC가 되면 Mac에서 platform-admin으로 로그인한 토큰을 bao login에 붙여 넣는다
#   - OIDC가 안 되면(Dex 장애, 새 클러스터) unseal key로 bao operator generate-root를 돌려
#     임시 root 토큰을 만들고, 작업 뒤 bao token revoke -self 로 바로 폐기한다
bao operator raft snapshot restore /tmp/openbao.snap
rm -f ~/.vault-token /tmp/openbao.snap
# 이후 seal 상태면 기존 unseal 절차, ESO ExternalSecret이 SecretSynced인지 확인
```

### 6-5. Garage 객체

6-2에서 꺼낸 파일을 쓰기 권한이 있는 key로 원래 bucket에 올린다.

```bash
rclone copy /restore/common-prod/images/2026 garage-write:common-prod/images/2026 --dry-run
```

## 7. Ansible로 옮기기

1~6을 직접 해 본 명령이 `ansible/roles/backup_host`의 어느 task가 되는지 대응표다. 직접 작성한다면
이 표의 왼쪽 명령을 오른쪽 파일에 옮기고, 이미 있는 파일과 비교해 본다.

| 수동 명령 | Ansible |
| --- | --- |
| `dnf install epel-release restic rclone` | `tasks/install.yml` (`ansible.builtin.dnf`) |
| `tailscale status` 확인 | `tasks/validate.yml` (`command` + `assert`) |
| 1-1 `mkfs.xfs`, fstab, `mount /backup` | `tasks/storage.yml` (`backup_storage_mode: device`) |
| 1-1 Proxmox 디스크 추가 | Terraform `backup_disks` (Ansible 아님) |
| `rclone.conf`, `restic-password`, 환경 변수 | `templates/rclone.conf.j2`, `templates/backup.env.j2` + `secrets.yml`(vault) |
| `restic init` | `tasks/configure.yml` (`restic cat config`로 있으면 건너뜀) |
| 5-2 ~ 5-3 명령 묶음 | `templates/homelab-backup.sh.j2` |
| 매일 03:30 실행, 실패 알림 | `templates/homelab-backup.{service,timer}.j2`, `homelab-backup-notify@.service.j2` |

적용:

```bash
cd ansible
make vault    # backup_garage_access_key_id, backup_garage_secret_access_key, backup_restic_password
make backup
```

경로는 Ansible과 같다 (`/etc/homelab-backup`, `/backup/restic`, `/backup/mirror`). 그래도 실행 전에 확인할 것:

- `group_vars/all.yml`은 `backup_storage_mode: device`, `backup_device`는 1-1 디스크의 by-id 경로다. `loop`로
  바꾸면 루트 디스크에 loop 이미지를 만들어 `/backup`에 마운트하므로, 1-1 디스크와 그 안의 실습 저장소가 가려진다.
- `device` 모드에서는 이미 있는 xfs를 다시 포맷하지 않고, fstab의 `/backup` 줄은 같은 경로라 Ansible
  값으로 바뀐다(줄이 두 개가 되지 않는다).
- `/etc/homelab-backup`의 rclone.conf·restic-password는 Ansible이 template으로 덮어쓴다. 6-3에서 추가한
  `[garage-restore]` 섹션도 사라진다(복원할 때 다시 추가).
- `secrets.yml`의 `backup_restic_password`는 5-1에서 만든 비밀번호(Bitwarden)와 같아야 한다. 다르면
  `restic cat config` 확인 단계에서 멈춘다(기존 저장소는 그대로).
- `backup_buckets`에는 `backup-postgres-prod`, `backup-postgres-dev`(3일), `backup-openbao`, `common-prod`,
  `common-dev`가 있다(기본 7일).
- 스냅샷 `--host`는 인벤토리 이름(`infra-bastion`)이다. 실습 때 `--host infra-bastion`으로 만든 스냅샷과 같은
  그룹이라 `forget`이 함께 정리한다.
- 처음에는 `--check --diff`로 바뀔 내용을 본 뒤 적용하고, timer를 기다리지 말고 한 번 직접 실행해 확인한다.

```bash
cd ansible
./scripts/run-ansible.sh playbooks/bastion/backup.yml -e @secrets.yml --ask-vault-pass --check --diff
make backup
# bastion
systemctl start homelab-backup.service && journalctl -u homelab-backup.service -n 30 --no-pager
systemctl list-timers homelab-backup.timer
restic snapshots   # (5-1 환경 변수) bucket별 새 스냅샷
```
