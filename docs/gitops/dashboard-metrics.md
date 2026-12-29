# 대시보드 지표와 수집 구성

Grafana 대시보드마다 어떤 namespace와 리소스를 어떤 쿼리로 보는지, 그 지표를 Prometheus가 어디서
수집하는지 정리한다. 대시보드 원본은 `gitops/platform/monitoring/dashboards/json/`이고, 이 문서는
그 JSON을 기준으로 작성했다. 쿼리 원문 전체는 JSON에서 자동 생성하는
[대시보드 쿼리 목록](dashboard-queries.md)에 있고, 이 문서는 대상과 범위를 요약한다. 패널을 고치면
`python3 .github/scripts/dashboard-queries.py`로 쿼리 목록을 다시 만들고 이 문서의 해당 표도 같이 고친다.
CI가 쿼리 목록이 최신인지 검사하고, 이 문서를 고치지 않으면 경고를 남긴다. 쿼리 문법은
[PromQL·LogQL 정리](promql.md), 전체 구성과 결정 배경은 [Observability](observability.md)를 참고한다.

## 공통 사항

| 항목 | 값 |
| --- | --- |
| 등록 방식 | `dashboards/kustomization.yaml`이 폴더별 ConfigMap(`grafana_dashboard: "1"`, `grafana_folder`)을 만들고 Grafana sidecar가 읽는다 |
| 데이터소스 | Prometheus(`$datasource`), Loki(`$loki`) 변수로 받는다 |
| 쿼리 언어 | 지표는 PromQL, 로그는 LogQL. SQL 데이터소스는 쓰지 않는다 |
| 보존 기간 | Prometheus 15일 또는 18GB, Loki 14일 |
| scrape 주기 | 30초(chart 기본값) |
| 기본 조회 범위 | 모든 대시보드 `now-6h`, 1분 자동 새로고침 |

## 대시보드 목록

| Grafana 폴더 | 대시보드 (uid) | JSON | 대상 namespace | 변수 |
| --- | --- | --- | --- | --- |
| 00 Overview | Homelab Overview (`homelab-overview`) | `00-overview/homelab-overview.json` | 클러스터 전체, 앱은 `api-.*\|jira.*` | - |
| 01 Infrastructure | 인프라 · 노드 (`homelab-infra-nodes`) | `01-infrastructure/infra-nodes.json` | 노드 단위, 로그는 `kube-system` | `node` |
| 02 Cluster | 클러스터 · Kubernetes (`homelab-k8s-cluster`) | `02-cluster/k8s-cluster.json` | `$namespace` | `namespace` |
| 02 Cluster | 클러스터 · 플랫폼 서비스 (`homelab-platform-services`) | `02-cluster/platform-services.json` | `openbao`, `garage`, `$pg_namespace`, ESO | `pg_namespace` |
| 02 Cluster | 클러스터 · Ingress · Edge (`homelab-ingress-edge`) | `02-cluster/ingress-edge.json` | `traefik`, `cloudflare-system`, cert-manager | `service` |
| 03 Application | 애플리케이션 (`homelab-application`) | `03-application/application.json` | `$namespace` | `namespace`, `pod`, `service`, `search` |
| 10 Common Backend | api-common-dev (`common-backend-api-common-dev`) | `10-common-backend/api-common-dev.json` | `api-common-dev` 고정 | `pod`, `service`, `search` |
| 10 Common Backend | api-common-prod (`common-backend-api-common-prod`) | `10-common-backend/api-common-prod.json` | `api-common-prod` 고정 | `pod`, `service`, `search` |

표의 쿼리는 핵심만 줄여 적었다. `[…]`는 `$__rate_interval` 또는 패널에 적힌 고정 구간이고, 수집되지
않을 때 0을 돌려주는 `or vector(0)`는 생략했다. 전체 식은 [대시보드 쿼리 목록](dashboard-queries.md)을 본다.

## 1. Homelab Overview

| 행 | 패널 | 대상 리소스 | 범위 | 쿼리 |
| --- | --- | --- | --- | --- |
| 인프라 | 노드 CPU / 메모리 / 루트 디스크 사용률 | node-exporter | 노드별, `/` | `1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[…]))`, `1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes`, `1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes` |
| 클러스터 | NotReady 노드 | kube-state-metrics | 전체 | `count(kube_node_status_condition{condition="Ready",status="true"} == 0)` |
| 클러스터 | 비정상 Pod | kube-state-metrics | 전체 | `sum(kube_pod_status_phase{phase=~"Pending\|Failed\|Unknown"})` |
| 클러스터 | 재시작 (1h) | kube-state-metrics | 전체, 1시간 | `sum(increase(kube_pod_container_status_restarts_total[1h]))` |
| 클러스터 | Replica 불일치 | kube-state-metrics | Deployment, StatefulSet, DaemonSet | 원하는 replica와 Ready replica가 다른 리소스 수의 합 |
| 클러스터 | 수집 실패 Target | Prometheus | 전체 | `count(up == 0)` |
| 클러스터 | 발생 중 알림 (stat, table) | Prometheus rule | warning, critical | `ALERTS{alertstate="firing",alertname!~"Watchdog\|InfoInhibitor",severity=~"warning\|critical"}` |
| 플랫폼 | OpenBao | OpenBao | `openbao` | `max(vault_core_unsealed) and on() (max(up{namespace="openbao"}) == 1)` |
| 플랫폼 | Garage / 오류 블록 | Garage | 전체 | `min(cluster_healthy)`, `max(block_resync_errored_blocks)` |
| 플랫폼 | PostgreSQL | CNPG instance | 전체 | `min(cnpg_collector_up)` |
| 플랫폼 | ESO 동기화 실패 | External Secrets | 전체 | `count(externalsecret_status_condition{condition="Ready",status="False"} == 1)` |
| 플랫폼 | 인증서 최단 만료 | cert-manager | 전체 | `min(certmanager_certificate_expiration_timestamp_seconds - time())` |
| 플랫폼 | Tunnel 연결 | cloudflared | 전체 | `sum(cloudflared_tunnel_ha_connections)` |
| 플랫폼 | Ingress 5xx | Traefik entrypoint | 5분 | `sum(rate(traefik_entrypoint_requests_total{code=~"5.."}[5m])) / sum(rate(traefik_entrypoint_requests_total[5m]))` |
| 애플리케이션 | 서비스별 트래픽 | Traefik service | `@internal` 제외, 5분 | 서비스별 요청/초, 5xx 비율, `histogram_quantile(0.95, … traefik_service_request_duration_seconds_bucket …)` |
| 애플리케이션 | 앱 Namespace Pod 상태 | kube-state-metrics | `api-.*\|jira.*` | `kube_pod_status_ready{condition="true"\|"false"}`, `increase(kube_pod_container_status_restarts_total[24h])` |

## 2. 인프라 · 노드

노드 쿼리는 모두 `* on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}`로 노드 이름을
붙인다. 아래 표에서는 이 부분을 생략했다.

| 행 | 패널 | 대상 리소스 | 범위 | 쿼리 |
| --- | --- | --- | --- | --- |
| 요약 | 노드 수 / node-exporter 수집 | node-exporter | `$node` | `count(node_uname_info)`, `sum(up{job="node-exporter"})` |
| 요약 | 최고 CPU / 메모리 / 루트 디스크 | node-exporter | `$node` | Overview와 같은 식에 `max()` |
| 요약 | 시간 동기화 이상 | node-exporter | `$node` | `count(node_timex_sync_status == 0)` |
| 요약 | 노드 요약 (table) | node-exporter | `$node` | CPU, 메모리, 디스크, `node_load1 / 코어 수`, `node_memory_MemTotal_bytes`, `time() - node_boot_time_seconds` |
| CPU | CPU 사용률 / Load1 ÷ 코어 수 | node-exporter | `$node` | `rate(node_cpu_seconds_total{mode="idle"}[…])`, `node_load1 / count by (instance) (node_cpu_seconds_total{mode="idle"})` |
| CPU | iowait / steal | node-exporter | `$node` | `rate(node_cpu_seconds_total{mode="iowait"\|"steal"}[…]) * 100` |
| 메모리 | 메모리 사용률 / 사용 가능 메모리 | node-exporter | `$node` | `node_memory_MemAvailable_bytes`, `node_memory_MemTotal_bytes` |
| 메모리 | OOM Kill | node-exporter | `$node` | `increase(node_vmstat_oom_kill[…])` |
| 디스크 | 파일시스템 사용률 | node-exporter | tmpfs·overlay·squashfs 등, `/run`, kubelet·containerd 경로 제외 | `1 - node_filesystem_avail_bytes / node_filesystem_size_bytes` |
| 디스크 | 24시간 뒤 예상 여유 공간 | node-exporter | 위와 같음, 최근 6시간 추세 | `predict_linear(node_filesystem_avail_bytes[6h], 24 * 3600)` |
| 디스크 | 디스크 util / 처리량 / 평균 지연 | node-exporter | loop·sr·ram 장치 제외 | `node_disk_io_time_seconds_total`, `node_disk_{read,written}_bytes_total`, `node_disk_{read,write}_time_seconds_total ÷ node_disk_{reads,writes}_completed_total` |
| 네트워크 | 수신·송신 / 오류·드롭 | node-exporter | lo, veth, cali, cni, flannel 등 가상 NIC 제외 | `node_network_{receive,transmit}_{bytes,errs,drop}_total` |
| 네트워크 | conntrack 사용률 / TCP ESTABLISHED | node-exporter | `$node` | `node_nf_conntrack_entries / node_nf_conntrack_entries_limit`, `node_netstat_Tcp_CurrEstab` |
| 시간 · 하드웨어 | 시간 오차 / FD 사용률 | node-exporter | `$node` | `node_timex_offset_seconds`, `node_filefd_allocated / node_filefd_maximum` |
| 로그 | kube-system 오류 로그 | Loki | `kube-system`, `$node` | `{namespace="kube-system", node=~"$node"} \|~ "(?i)(error\|fail\|panic)"` |

## 3. 클러스터 · Kubernetes

| 행 | 패널 | 대상 리소스 | 범위 | 쿼리 |
| --- | --- | --- | --- | --- |
| 요약 | NotReady 노드 / 노드 압박 상태 | kube-state-metrics | 전체 | `kube_node_status_condition{condition="Ready"}`, `{condition=~"MemoryPressure\|DiskPressure\|PIDPressure",status="true"}` |
| 요약 | Running / 비정상 Pod, 재시작 (1h), Replica 불일치 | kube-state-metrics | `$namespace` | Overview와 같은 식에 `namespace=~"$namespace"` |
| 요약 | 수집 실패 Target, 발생 중 알림 | Prometheus | 전체 | `up == 0`, `ALERTS{alertstate="firing",…}` |
| 문제 워크로드 | 비정상 Pod (table) | kube-state-metrics | `$namespace` | `sum by (namespace, pod, phase) (kube_pod_status_phase{phase=~"Pending\|Failed\|Unknown"}) > 0` |
| 문제 워크로드 | 컨테이너 대기 사유 | kube-state-metrics | `$namespace` | `kube_pod_container_status_waiting_reason > 0` |
| 문제 워크로드 | 최근 1시간 재시작 | kube-state-metrics | `$namespace` | `increase(kube_pod_container_status_restarts_total[1h]) > 0` |
| 문제 워크로드 | 마지막 종료 사유 (최근 7일) | kube-state-metrics | `$namespace`, 7일 | `kube_pod_container_status_last_terminated_{reason,timestamp,exitcode}` |
| 문제 워크로드 | Replica 부족 Deployment / StatefulSet | kube-state-metrics | `$namespace` | `kube_deployment_spec_replicas - kube_deployment_status_replicas_available > 0`, StatefulSet도 같은 방식 |
| 리소스 사용량 | Namespace별 CPU / 메모리 (working set) | cAdvisor(kubelet) | `$namespace`, `container!=""` | `rate(container_cpu_usage_seconds_total[…])`, `container_memory_working_set_bytes` |
| 리소스 사용량 | 노드별 CPU / 메모리 requests 할당률 | kube-state-metrics | Pending·Running Pod | `kube_pod_container_resource_requests / kube_node_status_allocatable` |
| 리소스 사용량 | 메모리 limit 대비 사용률 Top 10 | cAdvisor, kube-state-metrics | `$namespace` | `topk(10, container_memory_working_set_bytes / kube_pod_container_resource_limits{resource="memory"})` |
| 리소스 사용량 | CPU throttling 비율 Top 10 | cAdvisor | `$namespace` | `container_cpu_cfs_throttled_periods_total / container_cpu_cfs_periods_total` |
| 스토리지 | PVC 목록 (요청 용량) | kube-state-metrics | `$namespace` | `kube_persistentvolumeclaim_resource_requests_storage_bytes` + `kube_persistentvolumeclaim_info` |
| 스토리지 | PVC가 저장되는 노드 루트 디스크 | node-exporter | `k8s-worker.*`, `/` | 루트 디스크 사용률 |
| 컨트롤 플레인 | 컨트롤 플레인 수집 상태 | 각 컴포넌트 | apiserver, scheduler, controller-manager, coredns, kubelet, kube-state-metrics | `min by (job) (up{job=~"…"})` |
| 컨트롤 플레인 | API server 요청 / 지연 p99 | kube-apiserver | WATCH·CONNECT 제외 | `apiserver_request_total`, `histogram_quantile(0.99, … apiserver_request_sli_duration_seconds_bucket …)` |
| 컨트롤 플레인 | CoreDNS 응답 (rcode별) | CoreDNS | 전체 | `coredns_dns_responses_total` |
| 모니터링 스택 | 수집 실패 Target / 시계열 수 / 블록 크기 / 수집 샘플 | Prometheus | 전체 | `up == 0`, `prometheus_tsdb_head_series`, `prometheus_tsdb_storage_blocks_bytes`, `prometheus_tsdb_head_samples_appended_total` |
| 모니터링 스택 | Alertmanager 전송 실패 (1h) | Alertmanager | 전체 | `increase(alertmanager_notifications_failed_total[1h])` |
| 모니터링 스택 | Loki 수신량 / Alloy → Loki 전송·드롭 | Loki, Alloy | 전체 | `loki_distributor_bytes_received_total`, `loki_write_{sent,dropped}_entries_total` |
| 로그 | Namespace별 오류 로그 수 / 오류 로그 | Loki | `$namespace`, info·debug 제외 | `count_over_time({namespace=~"$namespace"} \|~ "(?i)(error\|exception\|fatal\|panic)" !~ "(?i)level…(info\|debug)" [$__interval])` |

## 4. 클러스터 · 플랫폼 서비스

| 행 | 패널 | 대상 리소스 | 범위 | 쿼리 |
| --- | --- | --- | --- | --- |
| OpenBao | 수집 / Seal 상태 / Active 노드 | OpenBao | `openbao` | `up{namespace="openbao"}`, `vault_core_unsealed`, `vault_core_active` |
| OpenBao | 활성 lease / 로그인 수 (분당) | OpenBao | 전체 | `vault_expire_num_leases`, `rate(vault_core_handle_login_request_count[5m]) * 60` |
| OpenBao | 요청 평균 지연 (stat) | OpenBao | 5분 | `increase(vault_core_handle_request_sum[5m]) / increase(vault_core_handle_request_count[5m])` |
| OpenBao 상세 | 요청 처리량 / 요청 평균 지연 | OpenBao | 전체, 로그인 | `vault_core_handle_request_{sum,count}`, `vault_core_handle_login_request_{sum,count}` |
| OpenBao 상세 | 스토리지(barrier) 평균 지연 | OpenBao | 전체 | `vault_barrier_{get,put}_{sum,count}` |
| OpenBao 상세 | 로그 (경고 이상) | Loki | `openbao` | `{namespace="openbao"} \|~ "(?i)(\[warn\|\[error\|permission denied\|sealed)"` |
| Garage | 수집 / 클러스터 정상 / 요청 처리 가능 / 오류 블록 | Garage | `garage` | `up{namespace="garage"}`, `cluster_healthy`, `cluster_available`, `block_resync_errored_blocks` |
| Garage | data / metadata 디스크 | Garage | volume별 | `1 - garage_local_disk_avail{volume="data"} / garage_local_disk_total{volume="data"}` |
| Garage 상세 | S3 요청 / 오류 / 지연 p95 | Garage | endpoint별 | `api_s3_request_counter`, `api_s3_error_counter`, `api_s3_request_duration_bucket` |
| Garage 상세 | 공개 이미지(web endpoint) 요청 | Garage | 전체 | `web_request_counter`, `web_error_counter` |
| Garage 상세 | 블록 읽기·쓰기 / Resync 큐 | Garage | 전체 | `block_bytes_{read,written}`, `block_resync_queue_length` |
| Garage 상세 | 로그 (경고 이상) | Loki | `garage`, 컨테이너 `garage` | `{namespace="garage", container="garage"} \|~ "(?i)( WARN \| ERROR \|error)"` |
| PostgreSQL | 인스턴스 / 커넥션 사용률 | CNPG instance | `$pg_namespace` | `cnpg_collector_up`, `cnpg_backends_total / cnpg_pg_settings_setting{name="max_connections"}` |
| PostgreSQL | DB 크기 / Deadlock (1h) | CNPG instance | `$pg_namespace` | `cnpg_pg_database_size_bytes`, `increase(cnpg_pg_stat_database_deadlocks[1h])` |
| PostgreSQL | 커넥션 (상태별) / 트랜잭션 / 초 | CNPG instance | `template*`, `postgres` DB 제외 | `cnpg_backends_total` (state별), `cnpg_pg_stat_database_xact_{commit,rollback}` |
| External Secrets | Ready / 동기화 실패 수, 실패 목록 | ESO | 전체 | `externalsecret_status_condition{condition="Ready",status="True"\|"False"} == 1` |
| External Secrets | OpenBao API 호출 / ExternalSecret별 동기화 오류 | ESO | provider, ExternalSecret별 | `externalsecret_provider_api_calls_count`, `externalsecret_sync_calls_error` |

## 5. 클러스터 · Ingress · Edge

| 행 | 패널 | 대상 리소스 | 범위 | 쿼리 |
| --- | --- | --- | --- | --- |
| 요약 | 전체 요청/초 / 5xx 비율 / p95 지연 | Traefik entrypoint | 5분 | `traefik_entrypoint_requests_total`, `traefik_entrypoint_request_duration_seconds_bucket` |
| 요약 | Traefik Pod / Tunnel 연결 / 인증서 최단 만료 | Traefik, cloudflared, cert-manager | - | `up{namespace="traefik"}`, `cloudflared_tunnel_ha_connections`, `certmanager_certificate_expiration_timestamp_seconds` |
| Traefik | 서비스별 요청 / 4xx·5xx / 지연 p95 | Traefik service | `$service` | `traefik_service_requests_total`, `traefik_service_request_duration_seconds_bucket` |
| Traefik | Entrypoint별 요청 / 열린 연결 / 설정 reload | Traefik | - | `traefik_entrypoint_requests_total`, `traefik_open_connections`, `traefik_config_reloads_total` |
| Cloudflare Tunnel | HA 연결 (Pod별) / 요청·오류 / 응답 코드 | cloudflared | - | `cloudflared_tunnel_ha_connections`, `cloudflared_tunnel_total_requests`, `cloudflared_tunnel_request_errors`, `cloudflared_tunnel_response_by_code` |
| TLS 인증서 | 인증서 (cert-manager) | cert-manager | namespace, name별 | `certmanager_certificate_expiration_timestamp_seconds - time()`, `certmanager_certificate_ready_status{condition="True"}` |
| 로그 | Traefik access log | Loki | `traefik` | `{namespace="traefik"} \|= "RequestPath" \| json … \| line_format …` |
| 로그 | Traefik / cloudflared 오류 로그 | Loki | `traefik`, `cloudflare-system` | `{namespace="traefik"} \|~ "(?i)(level=error\|…\| ERR )"`, `{namespace="cloudflare-system"} \|~ "(?i)( ERR \|error)"` |

## 6. 애플리케이션 / api-common-dev / api-common-prod

세 대시보드는 패널 구성이 같다. api-common 두 대시보드는 `$namespace`가 상수로 고정되어 있다. `$service`는 Traefik `service` label 중
namespace 이름을 포함한 값이다(Gateway provider의 service 이름이 `<namespace>-<service>-<port>` 형태).

| 행 | 패널 | 대상 리소스 | 범위 | 쿼리 |
| --- | --- | --- | --- | --- |
| 상태 | Ready / Not Ready Pod | kube-state-metrics | `$namespace` | `kube_pod_status_ready{condition="true"\|"false"}` |
| 상태 | 요청/초 / 5xx 비율 / p95 지연 | Traefik service | `$service`, 5분 | `traefik_service_requests_total`, `traefik_service_request_duration_seconds_bucket` |
| 상태 | 재시작 (24h) | kube-state-metrics | `$namespace` | `increase(kube_pod_container_status_restarts_total[24h])` |
| 트래픽 (RED) | 요청 (응답 코드별) / 오류 비율 (4xx, 5xx) / 지연 p50·p95·p99 | Traefik service | `$service` | 위와 같은 지표를 `$__rate_interval`로 계산 |
| Pod 리소스 | CPU / 메모리 (사용량, limit, request) | cAdvisor, kube-state-metrics | `$namespace`, `$pod` | `container_cpu_usage_seconds_total`, `container_memory_working_set_bytes`, `kube_pod_container_resource_{limits,requests}` |
| Pod 리소스 | 네트워크 / 재시작 | cAdvisor, kube-state-metrics | `$pod` | `container_network_{receive,transmit}_bytes_total`, `kube_pod_container_status_restarts_total` |
| 런타임 | JVM heap / GC에 쓴 시간 / JVM 스레드 | 앱 `/metrics` (Micrometer 또는 JMX exporter) | `$pod` | `jvm_memory_used_bytes\|jvm_memory_bytes_used{area="heap"}`, `jvm_gc_pause_seconds_sum\|jvm_gc_collection_seconds_sum`, `jvm_threads_live_threads\|jvm_threads_current` |
| 런타임 | HTTP 요청 (상태별) / 평균 응답 시간 Top 10 URI | Spring Actuator | `/actuator.*` 제외 | `http_server_requests_seconds_{count,sum}` |
| 런타임 | DB 커넥션 풀 / Tomcat 스레드 | HikariCP·DBCP, Tomcat | `$pod` | `hikaricp_connections_(active\|max\|pending)`, `basicdatasource_*`, `tomcat_threads_*`, `catalina_threadpool_*` |
| 로그 | 로그 레벨별 건수 / 로그 | Loki | `$namespace`, `$pod` | `count_over_time({…} \|~ "(?i)\b(error\|fatal)\b" [$__interval])`, `\|~ "(?i)\bwarn(ing)?\b"`, `\|~ "(?i)$search"` |

런타임 행은 앱이 지표를 노출해야 채워진다. 현재 api-common은 수집 대상이 아니어서 이 행이
`수집 안 됨`으로 보인다([애플리케이션](#애플리케이션) 참고).

## 플랫폼별 metric 수집 구성

### 수집 대상을 찾는 방식

이 클러스터의 Prometheus는 Prometheus Operator가 관리하며, **ServiceMonitor, PodMonitor CRD로만** 수집
대상을 찾는다. `additionalScrapeConfigs`로 kubernetes_sd 설정을 넣지 않았기 때문에 Pod나 Service에
`prometheus.io/scrape: "true"` annotation을 붙여도 수집되지 않는다.

| 방식 | 언제 쓰나 | 이 클러스터에서 |
| --- | --- | --- |
| ServiceMonitor | metric 포트가 Service에 노출되어 있을 때. Service selector → Endpoints → Pod 순으로 target을 찾는다 | Traefik, cert-manager, ESO, OpenBao, Garage, Loki, Alloy, kube-prometheus-stack 기본 대상 |
| PodMonitor | Service가 없거나 Pod마다 직접 긁어야 할 때. Pod label과 named port로 찾는다 | CNPG operator, PostgreSQL instance, cloudflared |
| `prometheus.io/*` annotation | kubernetes_sd + relabel 설정이 있는 Prometheus에서만 동작 | 사용하지 않음(설정 없음) |

Prometheus는 `*SelectorNilUsesHelmValues: false`로 release label과 관계없이 모든 namespace의 Monitor를
고른다. 그래서 각 컴포넌트는 monitoring 쪽 설정을 바꾸지 않고 **자기 Application 안에 Monitor만**
두면 된다. Monitor가 가리키는 포트는 이름(`port: metrics`)으로 지정하므로 Service나 컨테이너 포트에
같은 이름이 있어야 한다.

### 플랫폼별 구성

| 대상 | 방식 | 만드는 주체 | target 선택 | 포트 / path | 특이 설정 | 선언 위치 |
| --- | --- | --- | --- | --- | --- | --- |
| node-exporter | ServiceMonitor | kube-prometheus-stack chart 기본 | chart Service | `:9100` `/metrics` | DaemonSet, 모든 노드 | `platform/monitoring/values.yaml` |
| kube-state-metrics | ServiceMonitor | chart 기본 | chart Service | `http` `/metrics` | - | 같음 |
| kubelet / cAdvisor | ServiceMonitor | chart 기본 | `kube-system/…-kubelet` Service(operator 생성) | `:10250` `/metrics`, `/metrics/cadvisor` | HTTPS, SA token | 같음 |
| apiserver, coredns, scheduler, controller-manager | ServiceMonitor | chart 기본 | chart가 `kube-system`에 만든 Service | 각 컴포넌트 기본 포트 | bind 주소에 따라 down일 수 있음 | 같음 |
| etcd, kube-proxy | - | - | - | - | `kubeEtcd.enabled: false`, `kubeProxy.enabled: false` (mTLS, 127.0.0.1 bind) | 같음 |
| Prometheus, Alertmanager, operator, Grafana | ServiceMonitor | chart 기본 | chart Service | 각 기본 포트 | - | 같음 |
| Loki | ServiceMonitor | Loki chart | chart Service | chart 기본 metrics 포트 | `monitoring.serviceMonitor.enabled: true` | `platform/monitoring/loki/values.yaml` |
| Alloy | ServiceMonitor | Alloy chart | chart Service | chart 기본 metrics 포트 | `serviceMonitor.enabled: true` | `platform/monitoring/alloy/values.yaml` |
| Traefik | ServiceMonitor + metrics Service | Traefik chart | `platform-traefik-metrics` Service | `metrics` `/metrics` | `honorLabels: true`로 `service` label 보존 | `platform/traefik/values.yaml` (`metrics.prometheus`) |
| cert-manager | ServiceMonitor | cert-manager chart | controller Service | `:9402` `/metrics` | `honorLabels: true`로 Certificate의 `namespace` 보존 | `platform/cert-manager/values.yaml` (`prometheus.servicemonitor`) |
| External Secrets | ServiceMonitor | ESO chart | controller Service | `metrics` `/metrics` | `honorLabels: true`. CRD가 없으면 chart가 렌더를 건너뜀 | `platform/external-secrets/values.yaml` (`serviceMonitor`) |
| CNPG operator | PodMonitor | CNPG chart | operator Pod | `metrics` | `monitoring.podMonitorEnabled: true` | `platform/cloudnative-pg/values.yaml` |
| PostgreSQL instance | PodMonitor `postgres-dev`, `postgres-prod` | 직접 선언 | `cnpg.io/cluster: postgres-<env>` | `metrics`(`:9187`) | Cluster의 `enablePodMonitor`는 deprecated라 직접 선언 | `databases/postgres/base/podmonitor.yaml`, 대상 이름은 `overlays/<env>/patch-podmonitor.yaml` |
| OpenBao | ServiceMonitor | OpenBao chart | `platform-openbao-active` Service | 별도 listener `:8210` `/v1/sys/metrics` | `unauthenticated_metrics_access`는 8210 listener에만. sealed면 target이 사라짐 | `platform/openbao/values.yaml` (`serverTelemetry.serviceMonitor`, `server.extraPorts`, listener 설정) |
| Garage | ServiceMonitor `garage` | 직접 선언 | `app.kubernetes.io/name: garage`, `instance: platform-garage` Service | `admin`(`:3903`) `/metrics` | `metrics_token` 없이 내부 Service에서만 노출. web-proxy Pod는 `component` label로 제외 | `platform/garage/servicemonitor.yaml` |
| cloudflared | PodMonitor `cloudflared` | 직접 선언 | `app.kubernetes.io/name: cloudflared` | `metrics`(`:2000`) `/metrics` | `--metrics 0.0.0.0:2000`, Service 없음 | `platform/cloudflared/podmonitor.yaml` |
| api-common | 없음 | - | - | - | 대시보드 런타임 행이 비어 있음 | `apps/api-common/base/` |
| Argo CD, Kargo, Proxmox 호스트 | 없음 | - | - | - | 대시보드에도 패널 없음 | - |

`honorLabels: true`는 exporter가 내보낸 label이 target label(`namespace`, `service`, `job` 등)과 겹칠 때
exporter 값을 유지한다. 기본 동작에서는 target 값이 이기고 원래 값은 `exported_<label>`로 밀려나,
대시보드와 알림의 `namespace`, `service` 기준 집계가 어긋난다.

### 저장하지 않는 지표

대시보드(chart 기본 포함)와 알림 rule이 쓰지 않으면서 시계열이 많은 지표는 `platform/monitoring/values.yaml`의
`metricRelabelings`에서 버린다. 2026-12 기준 전체 약 10만 개 중 약 3만 7천 개다. 새 패널에서 아래 지표를 쓰려면
해당 항목을 먼저 지운다.

| 대상 | 버리는 지표 |
| --- | --- |
| apiserver | `apiserver_request_duration_seconds`(대신 `apiserver_request_sli_duration_seconds`), `apiserver_request_body_size_bytes`, `apiserver_response_sizes`, `apiserver_watch_*`(list 지연, cache 대기, event 크기), `apiserver_admission_controller_admission_duration_seconds`, `etcd_request_duration_seconds` |
| apiserver, controller-manager, scheduler | `workqueue_work_duration_seconds`, `kubernetes_feature_enabled` (kubelet은 뒤의 것만) |
| scheduler | `scheduler_plugin_execution_duration_seconds` |
| kubelet | `prober_probe_duration_seconds` |
| node-exporter | `node_ipvs_backend_*` |
| Grafana | `grafana_apiserver_request_*duration_seconds`, `grafana_http_response_size_bytes`, `grafana_feature_toggles_info` |
| kube-state-metrics | `kube_pod_tolerations` (`metricDenylist`) |

### 애플리케이션

api-common(Spring Boot)은 아직 지표를 노출하지 않는다. 런타임 행을 채우려면 다음 순서로 진행한다.

1. 앱에 `spring-boot-starter-actuator`, `micrometer-registry-prometheus`를 추가한다.
2. `management.server.port`를 업무 포트와 다른 포트로 두고 `management.endpoints.web.exposure.include=health,prometheus`를
   설정한다. HTTPRoute는 업무 포트만 가리키므로 관리 포트는 외부에 나가지 않는다. 지금처럼 같은 포트에서
   열면 `/api/v1/actuator/prometheus`가 Spring Security에 막혀 401을 돌려준다.
3. Deployment와 Service에 관리 포트를 `metrics` 이름으로 추가하고 `apps/api-common/base/`에 ServiceMonitor를 둔다.

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: api-common
spec:
  selector:
    matchLabels:
      app.kubernetes.io/name: api-common   # Service label에 맞춘다
  endpoints:
    - port: metrics                        # Service의 포트 이름
      path: /actuator/prometheus           # management.server.base-path 기준
      interval: 30s
```

Service 없이 Pod를 직접 수집하려면 같은 내용을 PodMonitor(`podMetricsEndpoints`)로 둔다. 현재
`apps-dev`, `apps-prod` AppProject의 `namespaceResourceWhitelist`에는 `monitoring.coreos.com` 그룹이 없으므로
`ServiceMonitor`(또는 `PodMonitor`)를 먼저 추가해야 sync된다. Jira Data Center는 Helm
`monitoring.exposeJmxMetrics: true`, `monitoring.serviceMonitor.create: true`로 JMX exporter와
ServiceMonitor를 함께 켠다.

### 수집 확인

```bash
# Monitor 목록
kubectl get servicemonitor,podmonitor -A

# Prometheus target 상태: Grafana Explore에서 조회해도 된다
#   up == 0                       → 수집 실패 target
#   count by (job) (up)           → job별 target 수
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090
# http://localhost:9090/targets
```

새 Monitor가 target에 보이지 않으면 selector label, 포트 이름, Prometheus Operator 로그 순서로 확인한다.

## 지표 참고 문서

| 대상 | 문서 |
| --- | --- |
| node-exporter | [prometheus/node_exporter](https://github.com/prometheus/node_exporter) |
| kube-state-metrics | [kube-state-metrics metrics](https://github.com/kubernetes/kube-state-metrics/tree/main/docs/metrics) |
| cAdvisor (container_*) | [cAdvisor Prometheus metrics](https://github.com/google/cadvisor/blob/master/docs/storage/prometheus.md) |
| Kubernetes 컴포넌트 (apiserver 등) | [Kubernetes Metrics Reference](https://kubernetes.io/docs/reference/instrumentation/metrics/) |
| CoreDNS | [CoreDNS metrics plugin](https://coredns.io/plugins/metrics/) |
| Traefik | [Traefik Metrics](https://doc.traefik.io/traefik/observability/metrics/overview/) |
| cert-manager | [cert-manager Prometheus Metrics](https://cert-manager.io/docs/devops-tips/prometheus-metrics/) |
| External Secrets | [ESO Metrics](https://external-secrets.io/latest/api/metrics/) |
| CloudNativePG | [CNPG Monitoring](https://cloudnative-pg.io/documentation/current/monitoring/) |
| OpenBao | [Telemetry metrics](https://openbao.org/docs/internals/telemetry/metrics/all/), [telemetry 설정](https://openbao.org/docs/configuration/telemetry/) |
| Garage | [Garage Monitoring](https://garagehq.deuxfleurs.fr/documentation/reference-manual/monitoring/) |
| cloudflared | [Cloudflare Tunnel metrics](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/monitor-tunnels/metrics/) |
| Loki / Alloy | [Loki meta-monitoring](https://grafana.com/docs/loki/latest/operations/meta-monitoring/) |
| Spring Boot | [Spring Boot Actuator Metrics](https://docs.spring.io/spring-boot/reference/actuator/metrics.html) |
| ServiceMonitor / PodMonitor | [Prometheus Operator API](https://prometheus-operator.dev/docs/api-reference/api/), [Getting started](https://prometheus-operator.dev/docs/developer/getting-started/) |
