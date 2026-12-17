# 장애 복구 Runbook

백업에서 데이터를 되돌릴 때 여기서 시작한다. 상황을 고르고, 공통 준비를 한 뒤, 플랫폼 문서대로 진행한다.
백업 구성은 [Bastion 일일 백업](../ansible/bastion-backup.md)에 있다.

표의 "검증"은 실제로 해 본 절차인지를 뜻한다. **미검증** 절차는 순서와 판단 기준까지만 적었다. 실행 중
막히면 멈추고 원인을 확인한 뒤 이 문서를 고친다.

## 상황별 절차

| 상황 | 절차 | 검증 |
| --- | --- | --- |
| DB 행·테이블을 실수로 지움, 잘못 바꿈 | [PostgreSQL 4. 일부 데이터 되돌리기](postgres-restore.md#4-일부-데이터-되돌리기) | 미검증 (복원까지는 검증) |
| DB를 특정 시각으로 되돌려 봐야 함 | [PostgreSQL 1-A](postgres-restore.md#1-a-garage-원본에서-복원)의 `recoveryTarget` | 미검증 (R2) |
| DB Cluster·PVC 손실, 워커 디스크 손상 | [PostgreSQL 5. 같은 이름으로 복구](postgres-restore.md#5-같은-이름으로-복구-cluster-손실) | 미검증 (R5) |
| 백업이 복원되는지 확인 (정기 검증) | [PostgreSQL 1~3](postgres-restore.md) | 검증 (2026-12-11, prod·dev) |
| OpenBao 경로 몇 개를 잃음, 값을 잘못 바꿈 | [OpenBao A. 임시 OpenBao에서 꺼내기](openbao-restore.md#a-임시-openbao에서-꺼내기) | 미검증 (R3) |
| OpenBao 데이터 전체 손실, PVC 손상 | [OpenBao B. 운영 OpenBao 덮어쓰기](openbao-restore.md#b-운영-openbao-덮어쓰기) | 미검증 (R3) |
| OpenBao가 sealed (`Running 0/1`) | 복원 아님. [트러블슈팅](../ansible/troubleshooting.md#openbao가-running-01인-경우)대로 unseal | - |
| Garage 객체 일부 삭제·덮어씀 | [Garage A. 객체 되돌리기](garage-restore.md#a-객체-되돌리기) | 미검증 (R6) |
| Garage 전체 손실 (PVC, dev 워커) | [Garage B. Garage 다시 만들기](garage-restore.md#b-garage-다시-만들기) | 미검증 |

백업이 없는 것은 Git에서 다시 만든다. etcd는 snapshot이 아직 없다 (R4). Control Plane을 잃으면 클러스터를
다시 설치하고 Argo CD가 Git을 다시 sync한다. 그 뒤 위 데이터 복원을 OpenBao -> Garage -> PostgreSQL 순서로 한다.
OpenBao는 bastion 사본만으로 복원되고, Garage를 새로 만들면 새 key를 OpenBao에 넣어야 하며, PostgreSQL 복원은
Garage(또는 임시 bucket)와 OpenBao의 백업 key가 있어야 하기 때문이다.

## 백업 위치와 기간

| 대상 | 1차 (클러스터 안) | 2차 (bastion `/backup`) | 백업 시각 (KST) |
| --- | --- | --- | --- |
| PostgreSQL prod | Garage `backup-postgres-prod`, 3일 (base + WAL) | restic tag `backup-postgres-prod`, 7일 | base 02:00, WAL 계속 |
| PostgreSQL dev | Garage `backup-postgres-dev`, 3일 | restic tag `backup-postgres-dev`, 3일 | base 02:10, WAL 계속 |
| OpenBao | Garage `backup-openbao`, 72시간 | restic tag `backup-openbao`, 7일 | 02:30 |
| Garage 객체 | (원본) `common-prod`, `common-dev` | restic tag `common-prod`·`common-dev`, 7일 | bastion 03:30 |

- 1차에 있는 시점이면 1차에서 복원한다 (빠르고 단계가 적다). Garage를 잃었거나 기간이 지났으면 2차를 쓴다.
- bastion `/backup/mirror/<bucket>`은 마지막 03:30 시점의 사본이다. 그보다 오래된 시점은 `restic restore`로 꺼낸다.
- Garage bucket·key 설정(metadata)은 백업하지 않는다. Garage를 잃으면 bucket·key를 다시 만든다.

## 공통 준비

1. **기록을 시작한다.** 장애 인지 시각, 마지막 정상 쓰기 시각(추정), 이후 각 단계 시각. RTO·RPO 계산에 쓴다.
2. **열쇠를 확인한다.** 없으면 복원해도 열 수 없다.
   - OpenBao unseal key: Bitwarden. OpenBao 복원과 OpenBao에서 Secret을 받는 모든 복구에 필요
   - restic 비밀번호: Bitwarden, bastion `/etc/homelab-backup/`. 2차 백업에 필요
   - Ansible Vault 비밀번호, age key: Bitwarden·Mac. bastion·클러스터를 다시 만들 때 필요
3. **bastion 백업을 멈춘다 (원본이 비었거나 망가졌을 때).** 03:30 `rclone sync`는 원본을 그대로 따라가므로
   빈 bucket을 가져오면 mirror가 비고, 그날 restic 스냅샷도 빈 상태로 바뀐다.

   ```bash
   sudo systemctl stop homelab-backup.timer       # bastion. 복구 뒤 start
   ```

4. **Argo CD 자동 sync를 멈춘다 (리소스를 지우거나 Git과 다르게 바꿀 때).** 하위 Application은 root-app이
   만들고 selfHeal하므로 root-app부터 멈춘다. 그대로 두면 지운 리소스를 Argo CD가 다시 만든다.
   명령은 PostgreSQL prod 기준이다. 다른 대상이면 `databases-postgres-prod`를 `databases-postgres-dev`,
   `platform-openbao`, `platform-garage`로 바꾼다.

   ```bash
   kubectl -n argocd patch application root-app --type merge -p '{"spec":{"syncPolicy":{"automated":null}}}'
   kubectl -n argocd patch application databases-postgres-prod --type merge -p '{"spec":{"syncPolicy":{"automated":null}}}'
   ```

   다시 켤 때는 root-app만 되돌리면 된다. root-app이 하위 Application의 syncPolicy를 Git 값으로 되돌린다.

   ```bash
   kubectl -n argocd patch application root-app --type merge \
     -p '{"spec":{"syncPolicy":{"automated":{"prune":true,"selfHeal":true}}}}'
   kubectl -n argocd get application databases-postgres-prod   # Synced / Healthy
   ```

복원용 임시 리소스(별도 이름의 Cluster, 임시 bucket·key, 꺼낸 파일)는 Git에 넣지 않고 kubectl로 만든다. 끝나면
각 문서의 "정리"대로 지운다. 운영 리소스를 백업으로 다시 만드는 경우는 남는 리소스이므로 Git(PR)으로 한다.

## 끝난 뒤

- [ ] 대상 Application `Synced` / `Healthy`, root-app 자동 sync 다시 켜짐
- [ ] 관련 ExternalSecret `SecretSynced`, 앱 Pod Ready, API 응답
- [ ] bastion timer 다시 켬 (`systemctl list-timers homelab-backup.timer`), 다음 날 백업 `완료` 확인
- [ ] 임시 리소스 정리 (각 문서 "정리"), Released PV와 워커 디렉터리
- [ ] 꺼낸 파일 삭제 (`/restore`, `/tmp`의 snapshot·dump), 임시 root 토큰 폐기
- [ ] RTO·RPO와 막힌 지점 기록, 이 문서와 플랫폼 문서 수정
