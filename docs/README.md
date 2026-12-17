# 문서

홈랩 프로젝트의 운영·설계 문서를 모아 둔 곳이다. 전체 개요는 [루트 README](../README.md)에서
시작한다. 컴포넌트별 설정 메모는 매니페스트 옆 README에 두고 아래에서 링크한다.
`*/issues/`는 작업 당시의 설계 기록이며 현재 상태의 기준이 아니다.

## Terraform

- [Terraform 운영](terraform/README.md) — Proxmox VM 프로비저닝

## Ansible / Kubespray

- [Ansible 운영](ansible/README.md) — 진입점, Make target, 실행 정책
- [아키텍처](ansible/architecture.md)
- [실행 방식](ansible/execution.md)
- [Kubernetes 설치](ansible/kubernetes-install.md)
- [Kubernetes 업그레이드](ansible/kubernetes-upgrade.md)
- [Helm CLI 업그레이드](ansible/helm-upgrade.md)
- [Argo CD 업그레이드](ansible/argocd-upgrade.md)
- [트러블슈팅](ansible/troubleshooting.md)
- [스크립트 책임](../ansible/scripts/README.md)

## GitOps / Argo CD

- [GitOps 운영](gitops/README.md) — 구조, Application 변경 절차, 검증
- [GitOps 아키텍처](gitops/architecture.md) — sync wave, 권한, 트래픽, 운영 한계
- [GitOps 검증 (CI)](gitops/validation.md)
- [Secret 관리](gitops/secrets.md) — SOPS/KSOPS, bootstrap Secret 회전
- [OpenBao + ESO](gitops/openbao-eso.md)
- [장애 복구 Runbook](gitops/disaster-recovery.md) — 상황별 복구 절차 선택, 공통 준비, 백업 위치
  - [PostgreSQL 복원](gitops/postgres-restore.md) — CNPG 백업을 새 Cluster로 복원, 일부 되돌리기, 같은 이름 복구
  - [OpenBao 복원](gitops/openbao-restore.md) — Raft snapshot을 임시 OpenBao 또는 운영 OpenBao에 복원
  - [Garage 복원](gitops/garage-restore.md) — restic 사본에서 객체 되돌리기, Garage 다시 만들기
- [플랫폼 업그레이드](gitops/platform-upgrade.md) — `platformVersions` 단계별 업그레이드
- [Observability](gitops/observability.md) — Prometheus, Grafana, Loki, Alloy, 알림 rule, 대시보드
- [대시보드 지표와 수집 구성](gitops/dashboard-metrics.md) — 대시보드별 쿼리, 플랫폼별 ServiceMonitor/PodMonitor
- [대시보드 쿼리 목록](gitops/dashboard-queries.md) — 대시보드 JSON에서 자동 생성
- [PromQL·LogQL 정리](gitops/promql.md) — 대시보드 쿼리 문법과 자주 하는 실수
- [Kargo 이미지 승격](gitops/promotion.md) — Warehouse, Stage, AppProject, credential, 구성 결정

### 컴포넌트 README

| 영역 | 문서 |
| --- | --- |
| AppProject 권한 | [argocd-control-plane](../gitops/clusters/homelab/argocd-control-plane/README.md) |
| Gateway | [gateway](../gitops/platform/gateway/README.md) |
| Storage | [local-path-provisioner](../gitops/platform/storageclass/local-path-provisioner/README.md) |
| DB operator | [cloudnative-pg](../gitops/platform/cloudnative-pg/README.md) |
| PostgreSQL | [postgres](../gitops/databases/postgres/README.md) |
| Object storage | [garage](../gitops/platform/garage/README.md) |
| 이미지 승격 | [kargo](../gitops/platform/kargo/README.md) |
| Monitoring | [monitoring](../gitops/platform/monitoring/README.md) |
| 애플리케이션 | [api-common](../gitops/apps/api-common/README.md) |
