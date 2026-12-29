# 외부 생존 감시 (healthchecks.io)

집 인터넷이나 Proxmox 호스트가 끊기면 클러스터 안의 Grafana와 Alertmanager도 알림을 보낼 수 없다.
각 노드가 5분마다 밖으로 신호를 보내고, 신호가 끊기면 healthchecks.io가 Discord로 알린다.

| slug | 보내는 곳 | 일정 / Grace |
| --- | --- | --- |
| `pve-host` | Proxmox 호스트 cron (직접 구성) | 5분 / 10분 |
| `infra-bastion`, `k8s-master`, `k8s-worker-prod`, `k8s-worker-dev` | `homelab-healthcheck.timer` | 5분 / 10분 |
| `homelab-backup` | `homelab-backup.service`가 끝날 때 성공·실패 전송 | `30 3 * * *` (Asia/Seoul) / 1시간 |

slug는 inventory hostname과 같아야 한다. 성공·실패 여부만 보내고 로그는 보내지 않는다.

## 적용

bastion의 `ansible/`에서 실행한다. `make vault`로 `healthchecks_ping_key`를 먼저 넣는다. 값이 없으면
생존·백업 신호를 구성하지 않고 건너뛴다. 노드 신호는 `make bootstrap`에도 포함되고, 백업 신호는
`make backup`이 구성한다.

```bash
make healthchecks
make backup
```

`make healthchecks`는 손으로 만든 `/etc/cron.d/healthchecks`와 `/etc/healthchecks.conf`를 노드에서 지운다.

Proxmox 호스트는 Ansible 대상에 넣지 않는다. bastion에 호스트 root 접속 권한을 주면 bastion이 침해됐을 때
모든 VM이 함께 위험해지기 때문이다. 호스트는 `/etc/healthchecks.conf`(0600)와
`/etc/cron.d/healthchecks`를 직접 관리한다.

## 확인

```bash
systemctl list-timers homelab-healthcheck.timer
sudo systemctl start homelab-healthcheck.service && echo OK
```

백업 신호는 `sudo systemctl start homelab-backup.service` 뒤 healthchecks.io의 `homelab-backup`에서 확인한다.

## Ping key 교체

유출되면 가짜 신호로 장애를 숨길 수 있다. healthchecks.io에서 새로 만든 뒤 `secrets.yml`을 바꾸고 위 두
명령을 다시 실행한다. Proxmox 호스트의 `/etc/healthchecks.conf`도 직접 바꾼다.
