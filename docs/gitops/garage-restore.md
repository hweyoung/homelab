# Garage 복원 (객체)

bastion restic 사본에서 Garage 객체를 되돌리는 절차다. 상황 고르기와 공통 준비는 [장애 복구 Runbook](disaster-recovery.md)에
있다. **전부 미검증 (R6에서 확정).** 막히면 멈추고 이 문서를 고친다.

| 섹션 | 쓰는 때 |
| --- | --- |
| A. 객체 되돌리기 | Garage는 정상이고 객체 일부를 지웠거나 덮어씀 |
| B. Garage 다시 만들기 | Garage metadata·data PVC 손실, dev 워커 손상 |

백업되는 것은 bucket 안의 객체뿐이다. bucket·key·layout(metadata)과 key 값은 백업하지 않으므로 B에서는 새로
만들고, 바뀐 key를 쓰는 곳을 모두 고친다.

**bastion timer를 먼저 멈춘다.** Garage가 비거나 객체가 지워진 상태에서 03:30 `rclone sync`가 돌면 mirror도 같이
지워지고 그날 restic 스냅샷이 그 상태로 바뀐다. 복원이 끝난 뒤 다시 켠다.

```bash
sudo systemctl stop homelab-backup.timer         # bastion
```

## A. 객체 되돌리기

명령은 `common-prod` 기준이다. 다른 bucket이면 이름만 바꾼다.

1. bastion (root)에서 꺼낸다. 마지막 03:30 시점이면 `/backup/mirror/<bucket>`을 그대로 써도 된다.

   ```bash
   set -a; . /etc/homelab-backup/backup.env; set +a; export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE RESTIC_CACHE_DIR
   restic snapshots --tag common-prod                       # 지우기 전 날짜의 스냅샷 ID
   install -d -m 700 /restore
   restic restore <스냅샷ID>:/backup/mirror/common-prod --tag common-prod --target /restore/common-prod \
     --include /images/2026                        # 필요한 경로만 (생략하면 bucket 전체)
   ```

2. k8s-master에서 쓰기 key를 임시로 만든다. bastion key는 읽기 전용이다. `--owner`는 주지 않는다.

   ```bash
   kubectl -n garage exec deploy/garage -- /garage key create restore-write                     # 별도 터미널, 출력 공유 금지
   kubectl -n garage exec deploy/garage -- /garage bucket allow --read --write --key restore-write common-prod
   ```

3. bastion에서 임시 설정 파일로 올린다. `/etc/homelab-backup/rclone.conf`는 Ansible이 관리하므로 건드리지 않는다.
   `copy`는 대상에만 있는 객체를 지우지 않고, 같은 이름은 백업본으로 덮어쓴다. `--dry-run`으로 덮어쓸 목록을 먼저 본다.

   ```bash
   ( umask 077; read -rp 'Key ID: ' a; read -rsp 'Secret key: ' s; echo
     printf '[garage-write]\ntype = s3\nprovider = Other\nenv_auth = false\naccess_key_id = %s\nsecret_access_key = %s\nregion = garage\nendpoint = http://garage-s3:3900\nforce_path_style = true\nno_check_bucket = true\n' \
       "$a" "$s" > /restore/rclone-write.conf )
   rclone --config /restore/rclone-write.conf copy /restore/common-prod garage-write:common-prod --dry-run
   rclone --config /restore/rclone-write.conf copy /restore/common-prod garage-write:common-prod
   rclone --config /restore/rclone-write.conf check /restore/common-prod garage-write:common-prod --one-way   # 꺼낸 파일이 모두 같은지
   ```

4. 확인: 이미지 URL(`curl -I https://images.okbear.dev/<bucket>/<경로>`)이나 앱에서 파일이 열리는지 본다.

**정리.**

```bash
kubectl -n garage exec deploy/garage -- /garage key delete --yes restore-write                # k8s-master
rm -rf /restore/common-prod /restore/rclone-write.conf    # bastion
sudo systemctl start homelab-backup.timer        # bastion
```

## B. Garage 다시 만들기

Garage를 잃으면 이것을 쓰는 곳이 함께 멈춘다. CNPG WAL archive (`ContinuousArchiving` False), OpenBao 백업
CronJob, 앱 이미지 업로드·URL, bastion 백업. 데이터는 bastion에 있으므로 Garage를 새로 만든 뒤 다시 채운다.
OpenBao도 잃었다면 OpenBao부터 복원한다 (bastion 사본으로 가능, 새 key를 넣을 곳이 필요).

1. 공통 준비: 기록 시작, bastion timer 멈춤, Argo CD 멈춤 (Application `platform-garage`).
2. 망가진 Garage를 지운다. PV는 Retain이므로 `Released`로 남는다. 복원이 끝날 때까지 지우지 않는다.

   ```bash
   kubectl -n garage get pvc                       # garage-metadata, garage-data
   kubectl -n garage delete pvc garage-metadata garage-data --wait=false
   kubectl -n garage delete pod -l app.kubernetes.io/name=garage   # 라벨은 get pod --show-labels로 확인
   ```

3. Argo CD를 다시 켜서 새 PVC로 Garage를 띄우고, [Garage README 배포 및 확인](../../gitops/platform/garage/README.md#배포-및-확인)대로
   layout을 적용한다. admin token은 새 metadata에 새로 생기므로 Garage UI token(`platform/garage/ui`)도 바뀐다.
4. bucket과 key를 다시 만든다. 권한은 [Garage README 권한 분리](../../gitops/platform/garage/README.md#권한-분리)와
   [bastion 백업 처음 구성](../ansible/bastion-backup.md#처음-구성)을 따른다.

   | bucket | 쓰기 key | 새 key 값을 넣을 곳 |
   | --- | --- | --- |
   | `common-prod`, `common-dev` | 앱 key (env별) | OpenBao `apps/common/<env>/image` |
   | `backup-postgres-prod` | `cnpg-backup-prod` | OpenBao `platform/backup/postgres-prod` |
   | `backup-postgres-dev` | `cnpg-backup-dev` | OpenBao `platform/backup/postgres-dev` |
   | `backup-openbao` | openbao 백업 key | OpenBao `platform/backup/openbao` |
   | 위 5개 (읽기만) | `backup-bastion` | bastion `make vault`의 `backup_garage_*` -> `make backup` |

   `common-*` bucket의 website 설정은 [외부 이미지 URL과 Bucket Routing](../../gitops/platform/garage/README.md#외부-이미지-url과-bucket-routing)대로 다시 한다.
5. 새 key 값을 OpenBao에 넣고 ExternalSecret을 다시 읽게 한 뒤 사용하는 Pod를 재시작한다.

   ```bash
   kubectl get externalsecret -A | grep -v SecretSynced
   kubectl -n <ns> annotate externalsecret <name> force-sync=$(date +%s) --overwrite
   ```

6. 객체를 다시 채운다. `common-*`는 A의 1·3번처럼 restic 최신 스냅샷을 통째로 꺼내 올린다 (쓰기 key는 앱 key나
   임시 key). `backup-*` bucket은 다시 채우지 않아도 된다. 옛 백업으로 복원해야 할 때만 [PostgreSQL 1-B](postgres-restore.md#1-b-bastion-restic-사본에서-복원)처럼
   bastion 사본에서 꺼낸다.
7. 새 백업을 바로 만든다. 빈 bucket에서 다시 시작하므로 다음 02:00까지 base backup이 없다.

   ```bash
   kubectl -n postgres-prod get cluster postgres-prod -o jsonpath='{.status.conditions[?(@.type=="ContinuousArchiving")].status}{"\n"}'
   kubectl -n postgres-prod apply -f - <<'EOF'
   apiVersion: postgresql.cnpg.io/v1
   kind: Backup
   metadata:
     name: postgres-prod-after-garage
   spec:
     cluster:
       name: postgres-prod
     method: plugin
     pluginConfiguration:
       name: barman-cloud.cloudnative-pg.io
   EOF
   kubectl -n openbao create job --from=cronjob/openbao-snapshot openbao-snapshot-after-garage
   ```

   dev도 같다 (`postgres-dev`).
8. bastion: 새 `backup-bastion` key로 `make backup`, 서비스를 한 번 수동 실행해 5개 bucket `완료`를 본 뒤 timer를 켠다.

   ```bash
   sudo systemctl start homelab-backup.service
   sudo journalctl -u homelab-backup.service -n 50 --no-pager
   sudo systemctl start homelab-backup.timer
   ```

**정리.**

- 2에서 남긴 `Released` PV 2개와 dev 워커 디렉터리 ([PostgreSQL 3. 정리](postgres-restore.md#3-정리)의 PV 명령)
- 임시 key, bastion `/restore`
- `kubectl -n openbao delete job openbao-snapshot-after-garage`. Backup 리소스는 남겨도 된다 (retention이 정리)
