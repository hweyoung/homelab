# OpenBao 복원 (Raft snapshot)

OpenBao snapshot에서 Secret을 되돌리는 절차다. 상황 고르기와 공통 준비는 [장애 복구 Runbook](disaster-recovery.md)에 있다.
**전부 미검증 (R3에서 확정).** 막히면 멈추고 이 문서를 고친다.

| 섹션 | 쓰는 때 | 운영 OpenBao |
| --- | --- | --- |
| A. 임시 OpenBao에서 꺼내기 | 경로 몇 개를 잃었거나 값을 잘못 바꿈 | 그대로 둠 |
| B. 운영 OpenBao 덮어쓰기 | 데이터 전체 손실, PVC 손상 | snapshot 시점으로 전부 되돌림 |

snapshot은 OpenBao 전체(모든 Secret, policy, auth 설정)다. 복원하면 snapshot 뒤에 바뀐 값도 되돌아간다.
그래서 일부만 필요하면 A로 꺼내서 운영 OpenBao에 다시 쓴다.

snapshot은 만든 OpenBao의 unseal key로만 열린다. **시작 전에 Bitwarden의 unseal key를 확인한다.** 2026-12-10
rotate-keys 이전 snapshot은 그 전 key가 필요하다 (지금 남아 있는 snapshot은 모두 이후 것이다).

## 0. snapshot 가져오기

| 위치 | 기간 | 꺼내는 법 |
| --- | --- | --- |
| bastion `/backup/mirror/backup-openbao/` | 마지막 03:30 시점 (최근 3일 파일) | 그대로 복사 |
| bastion restic tag `backup-openbao` | 7일 | `restic restore` |
| Garage `backup-openbao` | 72시간 | Garage가 살아 있을 때만 |

bastion (root):

```bash
ls -l /backup/mirror/backup-openbao/            # openbao-YYYYmmddTHHMMSSZ.snap (UTC)
# 더 오래된 시점이면
set -a; . /etc/homelab-backup/backup.env; set +a; export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE RESTIC_CACHE_DIR
restic snapshots --tag backup-openbao
install -d -m 700 /restore
restic restore <스냅샷ID>:/backup/mirror/backup-openbao --tag backup-openbao --target /restore/backup-openbao
```

고른 파일을 k8s-master의 `/tmp/openbao.snap`으로 복사하고 권한을 `0600`으로 둔다.

## A. 임시 OpenBao에서 꺼내기

운영 OpenBao와 다른 namespace에 임시 OpenBao를 띄워 snapshot을 복원하고 필요한 값만 읽는다. 데이터는 emptyDir라
Pod를 지우면 사라진다.

```bash
kubectl create namespace openbao-restore
kubectl -n openbao-restore apply -f - <<'EOF'
apiVersion: v1
kind: ConfigMap
metadata:
  name: bao-config
data:
  config.hcl: |
    storage "raft" {
      path    = "/data"
      node_id = "restore"
    }
    listener "tcp" {
      address     = "127.0.0.1:8200"
      tls_disable = true
    }
    api_addr      = "http://127.0.0.1:8200"
    cluster_addr  = "http://127.0.0.1:8201"
    disable_mlock = true
---
apiVersion: v1
kind: Pod
metadata:
  name: bao
spec:
  nodeSelector:
    homelab.okbear.dev/environment: prod
  tolerations:
    - key: homelab.okbear.dev/environment
      operator: Equal
      value: prod
      effect: NoSchedule
  containers:
    - name: bao
      image: quay.io/openbao/openbao:2.6.2
      command: ["bao", "server", "-config=/config/config.hcl"]
      env:
        - { name: BAO_ADDR, value: "http://127.0.0.1:8200" }
        - { name: HOME, value: /tmp }
      volumeMounts:
        - { name: config, mountPath: /config }
        - { name: data, mountPath: /data }
  volumes:
    - name: config
      configMap: { name: bao-config }
    - name: data
      emptyDir: {}
EOF
kubectl -n openbao-restore wait --for=condition=Ready pod/bao --timeout=2m || kubectl -n openbao-restore get pod bao
kubectl -n openbao-restore cp /tmp/openbao.snap bao:/tmp/openbao.snap
kubectl -n openbao-restore exec -it bao -- sh
```

Pod 안 (별도 터미널, 출력 공유 금지):

```bash
# 1) 임시 key로 초기화. 이 key와 root 토큰은 restore 직후 쓸모없어진다.
bao operator init -key-shares=1 -key-threshold=1
bao operator unseal                              # 위 임시 unseal key
bao login                                        # 위 임시 root 토큰
# 2) 다른 OpenBao의 snapshot이므로 -force
bao operator raft snapshot restore -force /tmp/openbao.snap
# 3) 이제 원래 OpenBao의 key로 잠긴다
bao status                                       # Sealed true면 원래 unseal key로 unseal (threshold 만큼)
bao operator unseal
# 4) 읽을 토큰: 원래 unseal key로 임시 root 토큰을 만든다
bao operator generate-root -init                 # 출력된 OTP를 기록
bao operator generate-root                       # 원래 unseal key 입력 (threshold 만큼) -> Encoded Token
bao operator generate-root -decode=<Encoded Token> -otp=<OTP>
bao login                                        # 위 토큰
bao kv get -mount=secret <경로>                   # 예: apps/common/prod/database
```

꺼낸 값은 운영 OpenBao에 평소 방법(관리자 로그인, UI 또는 `bao kv put`)으로 다시 쓰고, 해당 ExternalSecret을
다시 동기화한다 (B의 4번 명령).

**정리.** namespace를 지우면 Pod와 emptyDir 데이터가 같이 사라진다. 임시 root 토큰은 이 임시 OpenBao 안에서만
유효하다.

```bash
kubectl delete namespace openbao-restore
rm -f /tmp/openbao.snap                          # k8s-master. bastion의 /restore도 삭제
```

## B. 운영 OpenBao 덮어쓰기

OpenBao 전체를 snapshot 시점으로 되돌린다. snapshot 뒤에 바꾼 Secret은 다시 넣어야 하므로, 시작 전에 그 사이
변경(새 앱 Secret, key 교체)을 적어 둔다.

1. 공통 준비: 기록 시작. Pod·PVC를 지울 경우에만 Argo CD를 멈춘다 (Application `platform-openbao`).
2. 운영 OpenBao 상태에 따라 고른다.

   **B-1. OpenBao가 떠 있고 unseal할 수 있다 (데이터만 잘못됨).** 관리자 토큰으로 바로 복원한다.
   OIDC 로그인이 안 되면 A의 4)처럼 원래 unseal key로 임시 root 토큰을 만든다.

   ```bash
   kubectl -n openbao cp /tmp/openbao.snap platform-openbao-0:/tmp/openbao.snap
   kubectl -n openbao exec -it platform-openbao-0 -- sh
   bao login                                      # 관리자 토큰 (별도 터미널)
   bao operator raft snapshot restore /tmp/openbao.snap
   ```

   **B-2. PVC를 잃어 OpenBao가 초기화되지 않은 상태로 떴다.** A의 1)~3)과 같다. 임시 key로 init·unseal·login한 뒤
   `restore -force`, 그 다음 원래 unseal key로 unseal한다. PVC가 망가져 Pod가 뜨지 않으면 Released PV를 남긴 채
   PVC·Pod를 지우고 Argo CD를 다시 켜서 새로 만든다.

   ```bash
   kubectl -n openbao get pvc                     # data-platform-openbao-0 인지 확인
   kubectl -n openbao delete pvc <pvc> --wait=false; kubectl -n openbao delete pod platform-openbao-0
   ```

3. 상태 확인: `bao status`가 `Sealed false`, `HA Mode active`. Pod `1/1 Ready`.
4. ESO 동기화. ExternalSecret은 1시간마다 다시 읽으므로 바로 반영하려면 강제로 다시 읽게 한다.

   ```bash
   kubectl get externalsecret -A                  # STATUS SecretSynced
   kubectl -n <ns> annotate externalsecret <name> force-sync=$(date +%s) --overwrite
   ```

5. snapshot 뒤 변경분을 다시 넣는다. Garage를 다시 만들었다면 새 key를 `platform/backup/*`, `apps/common/*/image`,
   `platform/garage/ui`에 넣는다 ([Garage B](garage-restore.md#b-garage-다시-만들기)).
6. 앱 확인: 앱 Pod 재시작 뒤 Ready, OpenBao 백업 CronJob을 한 번 실행해 새 snapshot이 올라가는지 본다.

   ```bash
   kubectl -n openbao create job --from=cronjob/openbao-snapshot openbao-snapshot-after-restore
   ```

**정리.**

```bash
kubectl -n openbao exec platform-openbao-0 -- rm -f /tmp/openbao.snap
rm -f /tmp/openbao.snap                          # k8s-master
kubectl -n openbao delete job openbao-snapshot-after-restore
```

- Pod 안 `bao token revoke -self`로 임시 root 토큰을 폐기하고 `~/.vault-token`을 지운다.
- B-2에서 남긴 Released PV는 OpenBao가 정상인 것을 확인한 뒤 지운다 ([PostgreSQL 3. 정리](postgres-restore.md#3-정리)의 PV 명령과 같다).
- bastion `/restore/backup-openbao`를 지운다.
