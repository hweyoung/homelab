# Bastion 일일 백업

처음이라면 [백업 수동 실습](bastion-backup-manual.md)으로 명령어를 직접 실행해 본 뒤 이 문서대로 적용한다.

`infra-bastion`이 매일 Garage bucket을 가져와 `restic`으로 `/backup`에 보관한다. 클러스터는
`/backup`에 쓸 수 없다. 클러스터가 망가지거나 침해돼도 백업을 지울 수 없게 하기 위해서다.

```text
[클러스터]  CNPG·OpenBao 백업, 앱 객체 -> Garage bucket
[bastion]   03:30 systemd timer
              rclone sync   garage:<bucket> -> /backup/mirror/<bucket>  (tailnet garage-s3:3900, 읽기 전용 key)
              restic backup /backup/mirror/<bucket> --tag <bucket>
              restic forget --tag <bucket> --keep-daily <bucket별 일수>
              restic prune, 일요일 restic check
            실패 시 homelab-backup-notify@ -> Discord
```

| 구성 | 위치 |
| --- | --- |
| Role | `ansible/roles/backup_host` |
| Playbook | `ansible/playbooks/bastion/backup.yml` (`make backup`) |
| 변수 | `ansible/inventories/homelab/group_vars/all.yml`의 `backup_*` |
| 비밀 값 | `secrets.yml`의 `backup_*` (Ansible Vault) |
| S3 진입점 | `gitops/platform/garage/s3-tailnet-service.yaml` (tailnet 기기 `garage-s3`, 3900만) |
| 접근 제한 | tailnet 정책 (Tailscale 관리 콘솔, [수동 실습 4단계](bastion-backup-manual.md#4-bastion이-garage에-닿는-길-tailscale)) |
| bastion 파일 | `/etc/homelab-backup/`, `/usr/local/sbin/homelab-backup*`, `/backup` |

## 저장소

`backup_storage_mode`로 고른다.

| 모드 | 저장 위치 | 용도 |
| --- | --- | --- |
| `device` (현재) | 전용 디스크 (`backup_device`에 `/dev/disk/by-id/...`) | 최종 구성 |
| `loop` | bastion 루트 디스크 안 이미지 파일 (`backup_loop_image_size`) | 전용 디스크가 없을 때 임시 |

현재 구성은 `device`다. bastion scsi1 50G(`/dev/disk/by-id/scsi-0QEMU_QEMU_HARDDISK_drive-scsi1`, xfs 라벨
`hl-backup`)이고, 디스크 자체는 Terraform `backup_disks`가 관리한다. 붙이는 절차와 크기 근거는
[수동 실습 1-1](bastion-backup-manual.md#1-1-백업-전용-디스크-붙이기-backup)에 있다.

두 모드 모두 xfs로 만들고 `/backup`에 `nofail`로 마운트한다. 마운트가 실패하면 service의
`RequiresMountsFor`와 스크립트의 `mountpoint` 확인이 백업을 멈추므로 루트 디스크에 쓰지 않는다.
이미 파일시스템이 있으면 다시 포맷하지 않는다.

## 처음 구성

1. tailnet 정책에 `tag:garage-s3`와 bastion -> `tag:garage-s3` tcp:3900 허용을 넣고, Argo CD `garage`
   Application이 sync되어 bastion에서 `garage-s3:3900`에 닿는지 확인한다
   ([수동 실습 4단계](bastion-backup-manual.md#4-bastion이-garage에-닿는-길-tailscale)).
2. Garage에 bastion용 읽기 전용 key를 만들고, 가져올 bucket마다 `--read`만 준다.

   ```bash
   kubectl -n garage exec deploy/garage -- /garage key create backup-bastion
   kubectl -n garage exec deploy/garage -- \
     /garage bucket allow --read --key <KEY_ID> common-prod
   kubectl -n garage exec deploy/garage -- \
     /garage bucket allow --read --key <KEY_ID> common-dev
   ```

3. `make vault`로 `secrets.yml`에 `backup_*` 값을 넣는다 (`secrets.yml.example` 참고).
   `backup_restic_password`는 Bitwarden에도 저장한다. 이 값을 잃으면 `/backup` 전체를 열 수 없다.
4. 구성한다.

   ```bash
   make syntax
   make backup
   ```

5. 한 번 바로 실행해 확인한다.

   ```bash
   sudo systemctl start homelab-backup.service
   sudo journalctl -u homelab-backup.service -n 50 --no-pager
   systemctl list-timers homelab-backup.timer
   ```

## bucket 추가와 보관 기간

`backup_buckets`에 추가하고 `make backup`을 다시 실행한다. 보관 일수를 적지 않으면
`backup_keep_daily` (7일)를 쓴다. 새 bucket에도 `backup-bastion` key의 `--read` 권한을 준다.

```yaml
backup_buckets:
  - name: common-prod
  - name: common-dev
  - name: backup-postgres-prod
  - name: backup-postgres-dev
    keep_daily: 3
  - name: backup-openbao
```

보관 정리는 bucket tag별로 한다. 목록에서 뺀 bucket의 snapshot과 mirror 디렉터리는 자동으로
지우지 않는다.

## 확인

아래 명령은 bastion에서 root로 실행한다.

```bash
set -a; . /etc/homelab-backup/backup.env; set +a
export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE RESTIC_CACHE_DIR

restic snapshots --compact
restic snapshots --tag common-prod
df -h /backup
cat /var/lib/homelab-backup/last-success | xargs -I{} date -d @{}
```

## 복원

restic에서 꺼낸 뒤 원래 bucket이 아닌 새 bucket에 올려 비교한다. 운영 bucket을 바로 덮어쓰지 않는다.

```bash
restic restore latest --tag common-prod --target /tmp/restore-common-prod
```

꺼낸 파일은 `/tmp/restore-common-prod/backup/mirror/common-prod/` 아래에 있다. 새 bucket을 만들고
쓰기 권한이 있는 key로 업로드한다. `backup-bastion` key는 읽기 전용이라 업로드에 쓸 수 없다.
DB 백업 복원은 CNPG `bootstrap.recovery`가 이 bucket을 읽도록 한다. 절차: [PostgreSQL 복원](../gitops/postgres-restore.md)

## 알림

`backup_discord_webhook_url`이 있으면 실패와 `/backup` 사용률 `backup_usage_alert_percent` 이상을
Discord로 보낸다. 메시지에는 호스트, unit 이름, 사용률만 넣고 로그 원문은 보내지 않는다.

timer 자체가 돌지 않으면 알림이 오지 않는다. `last-success` 시각으로 확인한다.

## 주의

- bastion의 Tailscale 기기 키가 만료되면 Garage에 닿지 못해 백업이 실패한다. 관리 콘솔에서 bastion의
  key expiry를 끄거나 태그 기기로 등록한다.
- bastion을 Ephemeral auth key로 등록하지 않는다. 임시 노드는 한동안 오프라인이면 tailnet에서 자동으로
  제거되어 SSH 접속과 백업이 함께 끊긴다. 관리 콘솔 Machines에서 `Ephemeral` 배지가 없는지 확인한다.
- bastion을 다시 등록해 tailnet IP가 바뀌면 정책 `hosts`의 `infra-bastion` 주소도 바꾼다.
- tailnet 정책은 Git 밖(관리 콘솔)에 있다. 바꿀 때 수동 실습 4단계의 규칙과 맞는지 확인한다.
- loop 모드 이미지 크기를 늘리려면 timer를 멈추고 `/backup`을 내린 뒤 이미지 파일과 xfs를 키운다.
  전용 디스크로 옮길 때는 restic 저장소를 `restic copy` 또는 파일 복사로 옮긴 뒤 `device` 모드로 바꾼다.
- mirror 디렉터리는 평문이다. `/backup`과 하위 디렉터리는 `root 0700`이다.
