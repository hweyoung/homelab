# PostgreSQL 복원 (CNPG)

CNPG 백업을 새 Cluster로 복원하는 절차다. 상황 고르기와 공통 준비는 [장애 복구 Runbook](disaster-recovery.md)에 있다.

| 섹션 | 쓰는 때 | 검증 |
| --- | --- | --- |
| 1~3 별도 이름으로 복원, 비교, 정리 | 정기 복원 검증, 4의 앞 단계 | 검증 (2026-12-11) |
| 4 일부 데이터 되돌리기 | 원본은 살아 있고 행·테이블 일부를 잃음 | 미검증 |
| 5 같은 이름으로 복구 | 원본 Cluster·PVC를 잃음 | 미검증 (R5) |

1~4는 운영 Cluster를 덮어쓰지 않고 `<원본>-restore`라는 별도 이름으로 만든다. 백업 구성은 [Bastion 일일 백업](../ansible/bastion-backup.md), 명령어 하나씩의
설명은 [수동 실습 6-3](../ansible/bastion-backup-manual.md#6-3-cnpg-새-cluster로-복원)에 있다.

복원 리소스는 Git에 넣지 않고 kubectl로 만든다. 비교가 끝나면 바로 지우기 때문이다. Argo CD는 Git에서
만든 리소스만 관리하므로 같은 namespace에 있어도 건드리지 않는다. 운영 DB를 백업으로 다시 만드는 실제
장애 복구는 남는 리소스이므로 Git으로 한다.

## 어느 경로로 복원하나

| 경로 | 쓰는 때 | 기록 (2026-12-11) |
| --- | --- | --- |
| A. Garage 원본 bucket에서 바로 | Garage가 살아 있고 3일 안의 시점 | prod, 약 5MB, 생성 -> Ready 53초 |
| B. bastion restic 사본에서 | Garage 손실, 또는 3일보다 오래된 시점 (7일까지) | dev, 10.5MiB, 생성 -> Ready 53초 |

A는 같은 namespace의 기존 ObjectStore를 읽기만 하므로 임시 bucket·key가 필요 없다. B는 restic에서 꺼내
임시 bucket에 올리는 단계가 더 있다. 시간은 복원 Cluster 생성부터 Ready까지만 잰 값이다.

아래 명령은 k8s-master에서 실행하며 prod 값으로 적었다. dev는 `postgres-prod`를 `postgres-dev`로,
`garage-backup-prod`와 environment `prod`를 `-dev`·`dev`로, 크기 `20Gi`를 `10Gi`로 바꾼다.

## 0. 사전 확인

```bash
kubectl -n postgres-prod get backup                       # 최근 Backup이 completed인지
kubectl -n postgres-prod get cluster postgres-prod -o jsonpath='{.status.conditions[?(@.type=="ContinuousArchiving")].status}{"\n"}'
```

복원 Cluster는 원본과 같은 워커에 뜬다. local-path는 요청 크기를 미리 잡지 않으므로 워커의
`/opt/local-path-provisioner` 여유가 원본 데이터보다 큰지 본다.

**확인용 행 (선택).** base backup 뒤에 넣은 행이 복원본에 있으면 WAL 재생까지 된 것이다. INSERT와
`pg_switch_wal()`은 따로 실행한다. 한 번에 실행하면 COMMIT이 아직 올라가지 않은 다음 WAL 세그먼트에
기록되어 복원본에 행이 없다. 같은 이유로 마지막 WAL 세그먼트 안의 변경은 복원되지 않는다. 상한은
`archive_timeout`(기본 5분)이다.

```bash
kubectl -n postgres-prod exec postgres-prod-1 -c postgres -- psql -U postgres -d homelab \
  -c "CREATE TABLE IF NOT EXISTS rehearsal(id serial, note text, at timestamptz default now())" \
  -c "INSERT INTO rehearsal(note) VALUES ('before-restore')"
kubectl -n postgres-prod exec postgres-prod-1 -c postgres -- psql -U postgres -Atc "SELECT pg_switch_wal();"
```

B 경로라면 이 뒤에 bastion에서 한 번 더 가져온다 (`systemctl start homelab-backup.service`).

## 1-A. Garage 원본에서 복원

`plugins`를 넣지 않는다. 복원 Cluster가 WAL을 원본 경로에 쓰면 안 되기 때문이다.

```bash
kubectl -n postgres-prod apply -f - <<'EOF'
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: postgres-prod-restore
spec:
  instances: 1
  imageName: ghcr.io/cloudnative-pg/postgresql:18.4-standard-trixie
  storage:
    storageClass: local-path
    size: 20Gi
  bootstrap:
    recovery:
      source: origin
      # 시점 복구는 주석을 풀고 base backup 완료 이후 시각을 넣는다
      # recoveryTarget:
      #   targetTime: "2026-12-21 10:00:00+09"
  externalClusters:
    - name: origin
      plugin:
        name: barman-cloud.cloudnative-pg.io
        parameters:
          barmanObjectName: garage-backup-prod
          serverName: postgres-prod
  affinity:
    nodeSelector:
      homelab.okbear.dev/environment: prod
    tolerations:
      - key: homelab.okbear.dev/environment
        operator: Equal
        value: prod
        effect: NoSchedule
EOF
kubectl -n postgres-prod get pods -w | grep restore       # full-recovery Job -> 인스턴스 Pod (한 번 재생성됨)
```

## 1-B. bastion restic 사본에서 복원

1. k8s-master: 임시 bucket `restore-postgres`와 임시 key를 만든다. key에 `--owner`는 주지 않는다.
2. bastion: `restic restore latest:/backup/mirror/backup-postgres-prod --tag backup-postgres-prod --target /restore/...`
   로 꺼내 `rclone sync`로 임시 bucket에 올린다. bastion 기본 key는 읽기 전용이라 임시 key용 리모트를 따로 쓴다.
3. k8s-master: 임시 key로 Secret `restore-garage`와 ObjectStore `restore-store`(`s3://restore-postgres/`)를 만들고,
   1-A의 Cluster에서 `barmanObjectName`만 `restore-store`로 바꿔 적용한다. `serverName`은 원본 이름 그대로다.

명령은 [수동 실습 6-3](../ansible/bastion-backup-manual.md#6-3-cnpg-새-cluster로-복원)을 그대로 쓴다.

## 2. 비교

[compare-restore.py](../../gitops/databases/postgres/scripts/compare-restore.py)는 두 Cluster의 primary Pod에서
DB마다 테이블별 `count(*)`와 md5를 구해 Markdown 표로 출력한다. 전부 일치하면 종료 코드 0이다.
k8s-master에 레포가 없으면 파일만 복사해 실행한다 (`scp gitops/databases/postgres/scripts/compare-restore.py <k8s-master>:~/`).

```bash
python3 gitops/databases/postgres/scripts/compare-restore.py -n postgres-prod postgres-prod postgres-prod-restore
python3 gitops/databases/postgres/scripts/compare-restore.py -n postgres-prod postgres-prod postgres-prod-restore -d homelab   # DB 지정
```

- `pg_stat_user_tables.n_live_tup`은 복원되지 않는 통계라 0으로 보인다. 행 수는 `count(*)`로 본다.
- 원본에 복원 시점 이후 쓰기가 있는 테이블(예: `api_common`의 앱 테이블)은 불일치로 나온다. 그 테이블은
  복원 시점 이전 행만 따로 본다.
- md5는 테이블 전체를 읽는다. 큰 DB에서는 `-d`로 범위를 줄인다.

소요 시간:

```bash
kubectl -n postgres-prod get cluster postgres-prod-restore \
  -o jsonpath='{.metadata.creationTimestamp}{" -> "}{.status.conditions[?(@.type=="Ready")].lastTransitionTime}{"\n"}'
```

테이블 하나만 필요하면 복원본에서 `pg_dump -t`로 꺼낸다.

## 3. 정리

PV는 Retain이라 Cluster를 지워도 `Released`로 남고, 워커 디스크의 디렉터리도 남는다. CLAIM이
`postgres-prod/postgres-prod-restore-1`인 PV만 지운다.

```bash
kubectl -n postgres-prod delete cluster postgres-prod-restore
kubectl get pv | grep postgres-prod-restore
kubectl get pv <pv> -o jsonpath='{.spec.nodeAffinity.required.nodeSelectorTerms[0].matchExpressions[0].values[0]} {.spec.hostPath.path}{.spec.local.path}{"\n"}'
kubectl delete pv <pv>                          # 그 노드에서 위 경로도 삭제
```

B 경로였다면 ObjectStore `restore-store`, Secret `restore-garage`, 임시 bucket·key, bastion `/restore`와 rclone
리모트도 지운다 ([6-3 정리](../ansible/bastion-backup-manual.md#6-3-cnpg-새-cluster로-복원)).

## 4. 일부 데이터 되돌리기

**미검증.** 원본 Cluster는 정상이고 일부 행이나 테이블만 잃었을 때 쓴다. 원본을 백업 시점으로 통째로
되돌리지 않는다. 그 뒤에 쌓인 다른 데이터까지 잃기 때문이다.

1. 1-A(3일 안) 또는 1-B로 `postgres-prod-restore`를 만든다. 지운 시각을 알면 `recoveryTarget.targetTime`에 그 직전
   시각을 넣는다. 모르면 최신 시점으로 복원한다.
2. 복원본에서 필요한 데이터를 원본의 새 테이블 `<테이블>_restored`로 옮긴다. 원본 테이블에 바로 넣지 않는다.

   ```bash
   # 예: homelab DB의 public.rehearsal. 다른 테이블이면 DB(-d)와 테이블 이름을 바꾼다
   kubectl -n postgres-prod exec postgres-prod-1 -c postgres -- psql -U postgres -d homelab -c "CREATE TABLE public.rehearsal_restored (LIKE public.rehearsal)"
   kubectl -n postgres-prod exec postgres-prod-restore-1 -c postgres -- psql -U postgres -d homelab -c "COPY public.rehearsal TO STDOUT WITH CSV" \
     | kubectl -n postgres-prod exec -i postgres-prod-1 -c postgres -- psql -U postgres -d homelab -c "COPY public.rehearsal_restored FROM STDIN WITH CSV"
   ```

   `LIKE`는 컬럼만 복사하고 기본값·sequence는 가져오지 않는다. 테이블을 통째로 지웠다면 원본에 테이블이 없으므로
   복원본에서 `pg_dump -t public.rehearsal`로 정의까지 꺼내 넣는다.
3. 원본에서 차이를 보고 필요한 행만 넣는다. 기본 키가 `id`인 경우 예시다.

   ```sql
   SELECT count(*) FROM rehearsal_restored r WHERE NOT EXISTS (SELECT 1 FROM rehearsal o WHERE o.id = r.id);
   INSERT INTO rehearsal SELECT * FROM rehearsal_restored r WHERE NOT EXISTS (SELECT 1 FROM rehearsal o WHERE o.id = r.id);
   DROP TABLE rehearsal_restored;
   ```

4. 3. 정리대로 `postgres-prod-restore`를 지운다.

## 5. 같은 이름으로 복구 (Cluster 손실)

**미검증 (R5에서 확정).** `postgres-prod` Cluster나 PVC를 잃어 원본이 없을 때, 백업으로 같은 이름의 Cluster를
다시 만든다. 운영 리소스이므로 Git(PR)으로 하고, Argo CD가 빈 DB(`initdb`)를 먼저 만들지 않게 자동 sync를
멈춘 상태에서 진행한다. 원본이 살아 있으면 이 절차를 쓰지 않는다 (4로 간다).

1. [공통 준비](disaster-recovery.md#공통-준비)의 기록 시작, Argo CD 멈춤 (Application `databases-postgres-prod`).
2. 백업이 있는지 본다. Garage가 없거나 3일이 지났으면 1-B처럼 bastion 사본을 임시 bucket에 올리고, 아래
   `externalClusters`의 `barmanObjectName`을 그 ObjectStore로 바꾼다.

   ```bash
   kubectl -n postgres-prod get backup                       # 최근 completed
   kubectl -n postgres-prod get objectstore garage-backup-prod
   ```

3. 남은 Cluster를 지운다. PV는 Retain이므로 `Released`로 남는다. 복구를 확인할 때까지 PV와 워커 디렉터리는
   지우지 않는다 (마지막 사본일 수 있다).

   ```bash
   kubectl -n postgres-prod delete cluster postgres-prod
   kubectl get pv | grep "postgres-prod/postgres-prod-1"
   ```

4. PR로 prod overlay의 `patch-cluster.yaml`을 바꾼다.
   - `bootstrap.initdb: null` (base의 initdb 삭제) + `bootstrap.recovery`
   - `externalClusters`에 원본 백업 (`serverName: postgres-prod`)
   - WAL archiver의 `serverName`을 새 이름으로 바꾼다. 같은 이름이면 새 Cluster의 WAL이 복구 전 WAL과 같은
     경로에 섞인다. CNPG는 비어 있지 않은 WAL 경로로 archive를 시작하지 않는다.

   ```yaml
   spec:
     plugins:
       - name: barman-cloud.cloudnative-pg.io
         isWALArchiver: true
         parameters:
           barmanObjectName: garage-backup-prod
           serverName: postgres-prod-r1          # 복구할 때마다 r2, r3 ...
     bootstrap:
       initdb: null
       recovery:
         source: origin
         database: homelab
         owner: homelab
         secret:
           name: postgres-secret-prod
     externalClusters:
       - name: origin
         plugin:
           name: barman-cloud.cloudnative-pg.io
           parameters:
             barmanObjectName: garage-backup-prod
             serverName: postgres-prod               # 복구할 백업의 serverName
   ```

   `kustomize build gitops/databases/postgres/overlays/prod`로 bootstrap에 `recovery`만 남는지 확인하고 merge한다.
5. Argo CD 자동 sync를 다시 켠다. root-app -> `databases-postgres-prod` 순서로 sync되어 복구가 시작된다.

   ```bash
   kubectl -n postgres-prod get pods -w                       # full-recovery Job -> postgres-prod-1
   kubectl -n postgres-prod get cluster postgres-prod                  # Cluster in healthy state
   kubectl -n postgres-prod get cluster postgres-prod -o jsonpath='{.status.conditions[?(@.type=="ContinuousArchiving")].status}{"\n"}'
   ```

6. 확인한다.
   - 데이터: `rehearsal` 등 알고 있는 행, 앱 테이블의 최근 시각 (= RPO)
   - 계정: `api_common` Database·DatabaseRole 리소스 상태, `postgres-prod-app` Secret
   - 앱: api-common prod Deployment를 재시작하고 API 응답을 본다 (= RTO 끝)
   - 백업: on-demand `Backup`을 하나 만들어 `completed`인지 본다. 다음 02:00 ScheduledBackup도 확인
7. 정리
   - 3에서 남긴 `Released` PV와 워커 디렉터리를 지운다 (3. 정리의 PV 명령)
   - Garage의 옛 경로 `backup-postgres-prod/postgres-prod/`는 retention이 새 serverName에만 적용되므로 남는다.
     새 경로에 base backup이 3일 이상 쌓인 뒤 지운다. 쓰기 key가 필요하므로 k8s-master에서 Garage 관리자 CLI나 임시 key로 지운다.
   - 이 뒤로 1-A 복원은 `serverName: postgres-prod-r1`을 쓴다.
   - `bootstrap.recovery`를 Git에 남길지 `initdb`로 되돌릴지는 R5에서 정한다 (CNPG가 생성 뒤 bootstrap 변경을
     어떻게 다루는지 확인 필요).
