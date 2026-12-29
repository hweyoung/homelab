# 대시보드 쿼리 목록

<!-- 자동 생성 문서. 직접 고치지 말고 대시보드 JSON을 고친 뒤 아래 명령으로 다시 만든다. -->

`gitops/platform/monitoring/dashboards/json/`의 패널 쿼리를 그대로 옮긴 목록이다. 대시보드 JSON을
바꾸면 `python3 .github/scripts/dashboard-queries.py`로 다시 만든다. CI(GitOps Validate)가 이 문서가 최신인지 검사한다.
대상 리소스, 수집 구성, 요약 설명은 [대시보드 지표와 수집 구성](dashboard-metrics.md)을 본다.

## Homelab Overview

- uid: `homelab-overview`
- 파일: `json/00-overview/homelab-overview.json`

| 변수 | 유형 | 값 / 쿼리 |
| --- | --- | --- |
| `datasource` | datasource | `prometheus` |

| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |
| --- | --- | --- | --- | --- |
| ① 인프라 — 노드 | 노드 CPU 사용률 | bargauge | prometheus | `max by (nodename) ((1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval]))) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~".+"})` |
| ① 인프라 — 노드 | 노드 메모리 사용률 | bargauge | prometheus | `max by (nodename) ((1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~".+"})` |
| ① 인프라 — 노드 | 루트 디스크 사용률 | bargauge | prometheus | `max by (nodename) ((1 - node_filesystem_avail_bytes{mountpoint="/",fstype!~"tmpfs\|overlay"} / node_filesystem_size_bytes{mountpoint="/",fstype!~"tmpfs\|overlay"}) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~".+"})` |
| ② 클러스터 — Kubernetes | NotReady 노드 | stat | prometheus | `count(kube_node_status_condition{condition="Ready",status="true"} == 0) or vector(0)` |
| ② 클러스터 — Kubernetes | 비정상 Pod | stat | prometheus | `sum(kube_pod_status_phase{phase=~"Pending\|Failed\|Unknown"}) or vector(0)` |
| ② 클러스터 — Kubernetes | 재시작 (1h) | stat | prometheus | `round(sum(increase(kube_pod_container_status_restarts_total{}[1h]))) or vector(0)` |
| ② 클러스터 — Kubernetes | Replica 불일치 | stat | prometheus | `(count(kube_deployment_spec_replicas{} != kube_deployment_status_replicas_available{}) or vector(0)) + (count(kube_statefulset_replicas{} != kube_statefulset_status_replicas_ready{}) or vector(0)) + (count(kube_daemonset_status_desired_number_scheduled{} != kube_daemonset_status_number_ready{}) or vector(0))` |
| ② 클러스터 — Kubernetes | 수집 실패 Target | stat | prometheus | `count(up == 0) or vector(0)` |
| ② 클러스터 — Kubernetes | 발생 중 알림 | stat | prometheus | `count(ALERTS{alertstate="firing",alertname!~"Watchdog\|InfoInhibitor",severity=~"warning\|critical"}) or vector(0)` |
| ② 클러스터 — Kubernetes | 발생 중인 알림 | table | prometheus | `ALERTS{alertstate="firing",alertname!~"Watchdog\|InfoInhibitor",severity=~"warning\|critical"}` |
| ③ 플랫폼 서비스 | OpenBao | stat | prometheus | `(max(vault_core_unsealed) and on() (max(up{namespace="openbao"}) == 1)) or on() (max(up{namespace="openbao"}) * 0)` |
| ③ 플랫폼 서비스 | Garage | stat | prometheus | `min(cluster_healthy)` |
| ③ 플랫폼 서비스 | Garage 오류 블록 | stat | prometheus | `max(block_resync_errored_blocks)` |
| ③ 플랫폼 서비스 | PostgreSQL | stat | prometheus | `min(cnpg_collector_up)` |
| ③ 플랫폼 서비스 | ESO 동기화 실패 | stat | prometheus | `count(externalsecret_status_condition{condition="Ready",status="False"} == 1) or vector(0)` |
| ③ 플랫폼 서비스 | 인증서 최단 만료 | stat | prometheus | `min(certmanager_certificate_expiration_timestamp_seconds - time())` |
| ③ 플랫폼 서비스 | Tunnel 연결 | stat | prometheus | `sum(cloudflared_tunnel_ha_connections)` |
| ③ 플랫폼 서비스 | Ingress 5xx | stat | prometheus | `(sum(rate(traefik_entrypoint_requests_total{code=~"5.."}[5m])) or vector(0)) / sum(rate(traefik_entrypoint_requests_total[5m]))` |
| ④ 애플리케이션 | 서비스별 트래픽 (Traefik, 최근 5분) | table | prometheus | `sum by (service) (rate(traefik_service_requests_total{service!~".*@internal"}[5m]))`<br>`(sum by (service) (rate(traefik_service_requests_total{service!~".*@internal",code=~"5.."}[5m])) or (sum by (service) (rate(traefik_service_requests_total{service!~".*@internal"}[5m])) * 0)) / sum by (service) (rate(traefik_service_requests_total{service!~".*@internal"}[5m]))`<br>`histogram_quantile(0.95, sum by (le, service) (rate(traefik_service_request_duration_seconds_bucket{service!~".*@internal"}[5m])))` |
| ④ 애플리케이션 | 앱 Namespace Pod 상태 | table | prometheus | `sum by (namespace) (kube_pod_status_ready{condition="true",namespace=~"api-.*\|jira.*"})`<br>`sum by (namespace) (kube_pod_status_ready{condition="false",namespace=~"api-.*\|jira.*"})`<br>`round(sum by (namespace) (increase(kube_pod_container_status_restarts_total{namespace=~"api-.*\|jira.*"}[24h])))` |

## 01 · 인프라 · 노드

- uid: `homelab-infra-nodes`
- 파일: `json/01-infrastructure/infra-nodes.json`

| 변수 | 유형 | 값 / 쿼리 |
| --- | --- | --- |
| `datasource` | datasource | `prometheus` |
| `loki` | datasource | `loki` |
| `node` | query | `label_values(node_uname_info, nodename)` |

| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |
| --- | --- | --- | --- | --- |
| 요약 | 노드 수 | stat | prometheus | `count(node_uname_info{nodename=~"$node"})` |
| 요약 | node-exporter 수집 | stat | prometheus | `sum(up{job="node-exporter"})` |
| 요약 | 최고 CPU | stat | prometheus | `max((1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval]))) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})` |
| 요약 | 최고 메모리 | stat | prometheus | `max((1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})` |
| 요약 | 최고 루트 디스크 | stat | prometheus | `max((1 - node_filesystem_avail_bytes{mountpoint="/",fstype!~"tmpfs\|overlay"} / node_filesystem_size_bytes{mountpoint="/",fstype!~"tmpfs\|overlay"}) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})` |
| 요약 | 시간 동기화 이상 | stat | prometheus | `count(node_timex_sync_status * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"} == 0) or vector(0)` |
| 요약 | 노드 요약 | table | prometheus | `max by (nodename) ((1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval]))) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})`<br>`max by (nodename) ((1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})`<br>`max by (nodename) ((1 - node_filesystem_avail_bytes{mountpoint="/",fstype!~"tmpfs\|overlay"} / node_filesystem_size_bytes{mountpoint="/",fstype!~"tmpfs\|overlay"}) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})`<br>`max by (nodename) ((node_load1 / on(instance) count by (instance) (node_cpu_seconds_total{mode="idle"})) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})`<br>`max by (nodename) (node_memory_MemTotal_bytes * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})`<br>`max by (nodename) ((time() - node_boot_time_seconds) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"})` |
| CPU | CPU 사용률 | timeseries | prometheus | `(1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval]))) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| CPU | Load1 / 코어 수 | timeseries | prometheus | `(node_load1 / on(instance) count by (instance) (node_cpu_seconds_total{mode="idle"})) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| CPU | iowait / steal | timeseries | prometheus | `avg by (instance) (rate(node_cpu_seconds_total{mode="iowait"}[$__rate_interval])) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}`<br>`avg by (instance) (rate(node_cpu_seconds_total{mode="steal"}[$__rate_interval])) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| CPU | CPU 압박 (PSI) | timeseries | prometheus | `rate(node_pressure_cpu_waiting_seconds_total[$__rate_interval]) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 메모리 | 메모리 사용률 | timeseries | prometheus | `(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 메모리 | 사용 가능 메모리 | timeseries | prometheus | `node_memory_MemAvailable_bytes * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 메모리 | 메모리 압박 (PSI) | timeseries | prometheus | `rate(node_pressure_memory_waiting_seconds_total[$__rate_interval]) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 메모리 | OOM Kill (노드 커널) | timeseries | prometheus | `increase(node_vmstat_oom_kill[$__rate_interval]) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 디스크 | 파일시스템 사용률 | bargauge | prometheus | `(1 - node_filesystem_avail_bytes{fstype!~"tmpfs\|overlay\|squashfs\|nsfs\|ramfs\|fuse.*",mountpoint!~"/run.*\|/var/lib/(kubelet\|containerd).*"} / node_filesystem_size_bytes{fstype!~"tmpfs\|overlay\|squashfs\|nsfs\|ramfs\|fuse.*",mountpoint!~"/run.*\|/var/lib/(kubelet\|containerd).*"}) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 디스크 | 24시간 뒤 예상 여유 공간 | timeseries | prometheus | `predict_linear(node_filesystem_avail_bytes{fstype!~"tmpfs\|overlay\|squashfs\|nsfs\|ramfs\|fuse.*",mountpoint!~"/run.*\|/var/lib/(kubelet\|containerd).*"}[6h], 24 * 3600) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 디스크 | 디스크 사용 시간 (util) | timeseries | prometheus | `rate(node_disk_io_time_seconds_total{device!~"loop.*\|sr.*\|ram.*"}[$__rate_interval]) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 디스크 | 디스크 처리량 | timeseries | prometheus | `rate(node_disk_read_bytes_total{device!~"loop.*\|sr.*\|ram.*"}[$__rate_interval]) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}`<br>`rate(node_disk_written_bytes_total{device!~"loop.*\|sr.*\|ram.*"}[$__rate_interval]) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 디스크 | 디스크 평균 지연 | timeseries | prometheus | `(rate(node_disk_read_time_seconds_total{device!~"loop.*\|sr.*\|ram.*"}[$__rate_interval]) / rate(node_disk_reads_completed_total{device!~"loop.*\|sr.*\|ram.*"}[$__rate_interval])) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}`<br>`(rate(node_disk_write_time_seconds_total{device!~"loop.*\|sr.*\|ram.*"}[$__rate_interval]) / rate(node_disk_writes_completed_total{device!~"loop.*\|sr.*\|ram.*"}[$__rate_interval])) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 네트워크 | 네트워크 수신/송신 | timeseries | prometheus | `rate(node_network_receive_bytes_total{device!~"lo\|veth.*\|cali.*\|cni.*\|flannel.*\|kube-ipvs.*\|nodelocaldns\|tunl.*\|vxlan.*\|docker.*\|br-.*\|lxc.*"}[$__rate_interval]) * 8 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}`<br>`rate(node_network_transmit_bytes_total{device!~"lo\|veth.*\|cali.*\|cni.*\|flannel.*\|kube-ipvs.*\|nodelocaldns\|tunl.*\|vxlan.*\|docker.*\|br-.*\|lxc.*"}[$__rate_interval]) * 8 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 네트워크 | 네트워크 오류/드롭 | timeseries | prometheus | `rate(node_network_receive_errs_total{device!~"lo\|veth.*\|cali.*\|cni.*\|flannel.*\|kube-ipvs.*\|nodelocaldns\|tunl.*\|vxlan.*\|docker.*\|br-.*\|lxc.*"}[$__rate_interval]) + rate(node_network_receive_drop_total{device!~"lo\|veth.*\|cali.*\|cni.*\|flannel.*\|kube-ipvs.*\|nodelocaldns\|tunl.*\|vxlan.*\|docker.*\|br-.*\|lxc.*"}[$__rate_interval]) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}`<br>`rate(node_network_transmit_errs_total{device!~"lo\|veth.*\|cali.*\|cni.*\|flannel.*\|kube-ipvs.*\|nodelocaldns\|tunl.*\|vxlan.*\|docker.*\|br-.*\|lxc.*"}[$__rate_interval]) + rate(node_network_transmit_drop_total{device!~"lo\|veth.*\|cali.*\|cni.*\|flannel.*\|kube-ipvs.*\|nodelocaldns\|tunl.*\|vxlan.*\|docker.*\|br-.*\|lxc.*"}[$__rate_interval]) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 네트워크 | conntrack 사용률 | timeseries | prometheus | `(node_nf_conntrack_entries / node_nf_conntrack_entries_limit) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 네트워크 | TCP 연결 (ESTABLISHED) | timeseries | prometheus | `node_netstat_Tcp_CurrEstab * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 시간 · 하드웨어 | 시간 오차 | timeseries | prometheus | `node_timex_offset_seconds * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 시간 · 하드웨어 | 파일 디스크립터 사용률 | timeseries | prometheus | `(node_filefd_allocated / node_filefd_maximum) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 시간 · 하드웨어 | 온도 | timeseries | prometheus | `max by (instance, chip) (node_hwmon_temp_celsius) * on(instance) group_left(nodename) node_uname_info{nodename=~"$node"}` |
| 로그 | kube-system 오류 로그 (선택한 노드) | logs | loki | `` {namespace="kube-system", node=~"$node"} \|~ `(?i)(error\|fail\|panic)` `` |

## 02 · 클러스터 · Ingress · Edge

- uid: `homelab-ingress-edge`
- 파일: `json/02-cluster/ingress-edge.json`

| 변수 | 유형 | 값 / 쿼리 |
| --- | --- | --- |
| `datasource` | datasource | `prometheus` |
| `loki` | datasource | `loki` |
| `service` | query | `label_values(traefik_service_requests_total, service)` |

| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |
| --- | --- | --- | --- | --- |
| 요약 | 전체 요청 / 초 | stat | prometheus | `sum(rate(traefik_entrypoint_requests_total[5m]))` |
| 요약 | 5xx 비율 | stat | prometheus | `(sum(rate(traefik_entrypoint_requests_total{code=~"5.."}[5m])) or vector(0)) / sum(rate(traefik_entrypoint_requests_total[5m]))` |
| 요약 | p95 지연 | stat | prometheus | `histogram_quantile(0.95, sum by (le) (rate(traefik_entrypoint_request_duration_seconds_bucket[5m])))` |
| 요약 | Traefik Pod | stat | prometheus | `sum(up{namespace="traefik"})` |
| 요약 | Tunnel 연결 | stat | prometheus | `sum(cloudflared_tunnel_ha_connections)` |
| 요약 | 인증서 최단 만료 | stat | prometheus | `min(certmanager_certificate_expiration_timestamp_seconds - time())` |
| Traefik (Gateway API) | 서비스별 요청 | timeseries | prometheus | `sum by (service) (rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))` |
| Traefik (Gateway API) | 서비스별 4xx / 5xx | timeseries | prometheus | `sum by (service, code) (rate(traefik_service_requests_total{code=~"[45]..",service=~"$service"}[$__rate_interval]))` |
| Traefik (Gateway API) | 서비스별 지연 p95 | timeseries | prometheus | `histogram_quantile(0.95, sum by (le, service) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))` |
| Traefik (Gateway API) | Entrypoint별 요청 (코드별) | timeseries | prometheus | `sum by (entrypoint, code) (rate(traefik_entrypoint_requests_total[$__rate_interval]))` |
| Traefik (Gateway API) | 열린 연결 | timeseries | prometheus | `sum by (entrypoint) (traefik_open_connections)` |
| Traefik (Gateway API) | 설정 reload | timeseries | prometheus | `sum(increase(traefik_config_reloads_total[5m]))` |
| Cloudflare Tunnel | Tunnel HA 연결 (Pod별) | timeseries | prometheus | `sum by (pod) (cloudflared_tunnel_ha_connections)` |
| Cloudflare Tunnel | Tunnel 요청 / 오류 | timeseries | prometheus | `sum(rate(cloudflared_tunnel_total_requests[$__rate_interval]))`<br>`sum(rate(cloudflared_tunnel_request_errors[$__rate_interval]))` |
| Cloudflare Tunnel | Tunnel 응답 코드 | timeseries | prometheus | `sum by (status_code) (rate(cloudflared_tunnel_response_by_code[$__rate_interval]))` |
| TLS 인증서 | 인증서 (cert-manager) | table | prometheus | `max by (namespace, name) (certmanager_certificate_expiration_timestamp_seconds - time())`<br>`max by (namespace, name) (certmanager_certificate_ready_status{condition="True"})` |
| 로그 | Traefik access log | logs | loki | `` {namespace="traefik"} \|= `"RequestPath"` \| json status="DownstreamStatus", method="RequestMethod", host="RequestHost", path="RequestPath", duration="Duration", svc="ServiceName", cf_ip="[\"request_Cf-Connecting-Ip\"]", client="ClientHost" \| line_format `{{.status}} {{.method}} {{.host}}{{.path}} {{or .cf_ip .client}} {{div .duration 1000000}}ms {{.svc}}` `` |
| 로그 | Traefik 오류 로그 | logs | loki | `` {namespace="traefik"} \|~ `(?i)(level=error\|"level":"error"\| ERR )` != `"RequestPath"` `` |
| 로그 | cloudflared 오류 로그 | logs | loki | `` {namespace="cloudflare-system"} \|~ `(?i)( ERR \|error)` `` |

## 02 · 클러스터 · Kubernetes

- uid: `homelab-k8s-cluster`
- 파일: `json/02-cluster/k8s-cluster.json`

| 변수 | 유형 | 값 / 쿼리 |
| --- | --- | --- |
| `datasource` | datasource | `prometheus` |
| `loki` | datasource | `loki` |
| `namespace` | query | `label_values(kube_namespace_status_phase, namespace)` |

| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |
| --- | --- | --- | --- | --- |
| 요약 | NotReady 노드 | stat | prometheus | `count(kube_node_status_condition{condition="Ready",status="true"} == 0) or vector(0)` |
| 요약 | 노드 압박 상태 | stat | prometheus | `count(kube_node_status_condition{condition=~"MemoryPressure\|DiskPressure\|PIDPressure",status="true"} == 1) or vector(0)` |
| 요약 | Running Pod | stat | prometheus | `sum(kube_pod_status_phase{phase="Running",namespace=~"$namespace"})` |
| 요약 | 비정상 Pod | stat | prometheus | `sum(kube_pod_status_phase{phase=~"Pending\|Failed\|Unknown",namespace=~"$namespace"}) or vector(0)` |
| 요약 | 재시작 (1h) | stat | prometheus | `round(sum(increase(kube_pod_container_status_restarts_total{namespace=~"$namespace"}[1h]))) or vector(0)` |
| 요약 | Replica 불일치 | stat | prometheus | `(count(kube_deployment_spec_replicas{namespace=~"$namespace"} != kube_deployment_status_replicas_available{namespace=~"$namespace"}) or vector(0)) + (count(kube_statefulset_replicas{namespace=~"$namespace"} != kube_statefulset_status_replicas_ready{namespace=~"$namespace"}) or vector(0)) + (count(kube_daemonset_status_desired_number_scheduled{namespace=~"$namespace"} != kube_daemonset_status_number_ready{namespace=~"$namespace"}) or vector(0))` |
| 요약 | 수집 실패 Target | stat | prometheus | `count(up == 0) or vector(0)` |
| 요약 | 발생 중 알림 | stat | prometheus | `count(ALERTS{alertstate="firing",alertname!~"Watchdog\|InfoInhibitor",severity=~"warning\|critical"}) or vector(0)` |
| 문제 워크로드 | 비정상 Pod | table | prometheus | `sum by (namespace, pod, phase) (kube_pod_status_phase{phase=~"Pending\|Failed\|Unknown",namespace=~"$namespace"}) > 0` |
| 문제 워크로드 | 컨테이너 대기 사유 | table | prometheus | `sum by (namespace, pod, container, reason) (kube_pod_container_status_waiting_reason{namespace=~"$namespace"}) > 0` |
| 문제 워크로드 | 최근 1시간 재시작 | table | prometheus | `round(sum by (namespace, pod, container) (increase(kube_pod_container_status_restarts_total{namespace=~"$namespace"}[1h]))) > 0` |
| 문제 워크로드 | 마지막 종료 사유 (최근 7일) | table | prometheus | `(max by (namespace, pod, container) (kube_pod_container_status_last_terminated_timestamp{namespace=~"$namespace"} > time() - 7 * 86400)) * 1000 * on(namespace, pod, container) group_left(reason) max by (namespace, pod, container, reason) (kube_pod_container_status_last_terminated_reason{namespace=~"$namespace"} == 1)`<br>`max by (namespace, pod, container) (kube_pod_container_status_last_terminated_exitcode{namespace=~"$namespace"}) * on(namespace, pod, container) group_left(reason) max by (namespace, pod, container, reason) (kube_pod_container_status_last_terminated_reason{namespace=~"$namespace"} == 1) and on(namespace, pod, container) max by (namespace, pod, container) (kube_pod_container_status_last_terminated_timestamp{namespace=~"$namespace"} > time() - 7 * 86400)` |
| 문제 워크로드 | Replica 부족 Deployment / StatefulSet | table | prometheus | `(kube_deployment_spec_replicas{namespace=~"$namespace"} - kube_deployment_status_replicas_available{namespace=~"$namespace"}) > 0`<br>`(kube_statefulset_replicas{namespace=~"$namespace"} - kube_statefulset_status_replicas_ready{namespace=~"$namespace"}) > 0` |
| 리소스 사용량 | Namespace별 CPU 사용량 | timeseries | prometheus | `sum by (namespace) (rate(container_cpu_usage_seconds_total{container!="",image!="",namespace=~"$namespace"}[$__rate_interval]))` |
| 리소스 사용량 | Namespace별 메모리 사용량 (working set) | timeseries | prometheus | `sum by (namespace) (container_memory_working_set_bytes{container!="",image!="",namespace=~"$namespace"})` |
| 리소스 사용량 | 노드별 CPU requests 할당률 | bargauge | prometheus | `sum by (node) (kube_pod_container_resource_requests{resource="cpu"} * on(namespace, pod) group_left() max by (namespace, pod) (kube_pod_status_phase{phase=~"Pending\|Running"} == 1)) / sum by (node) (kube_node_status_allocatable{resource="cpu"}) * 100` |
| 리소스 사용량 | 노드별 메모리 requests 할당률 | bargauge | prometheus | `sum by (node) (kube_pod_container_resource_requests{resource="memory"} * on(namespace, pod) group_left() max by (namespace, pod) (kube_pod_status_phase{phase=~"Pending\|Running"} == 1)) / sum by (node) (kube_node_status_allocatable{resource="memory"}) * 100` |
| 리소스 사용량 | 메모리 limit 대비 사용률 Top 10 | table | prometheus | `topk(10, max by (namespace, pod, container) (container_memory_working_set_bytes{container!="",image!="",namespace=~"$namespace"} / on(namespace, pod, container) group_left() max by (namespace, pod, container) (kube_pod_container_resource_limits{resource="memory",namespace=~"$namespace"})) * 100)` |
| 리소스 사용량 | CPU throttling 비율 Top 10 | timeseries | prometheus | `topk(10, sum by (namespace, pod) (rate(container_cpu_cfs_throttled_periods_total{container!="",namespace=~"$namespace"}[$__rate_interval])) / sum by (namespace, pod) (rate(container_cpu_cfs_periods_total{container!="",namespace=~"$namespace"}[$__rate_interval])) * 100)` |
| 스토리지 (local-path) | PVC 목록 (요청 용량) | table | prometheus | `max by (namespace, persistentvolumeclaim) (kube_persistentvolumeclaim_resource_requests_storage_bytes{namespace=~"$namespace"}) * on(namespace, persistentvolumeclaim) group_left(storageclass, volumename) max by (namespace, persistentvolumeclaim, storageclass, volumename) (kube_persistentvolumeclaim_info)` |
| 스토리지 (local-path) | PVC가 저장되는 노드 루트 디스크 | bargauge | prometheus | `max by (nodename) ((1 - node_filesystem_avail_bytes{mountpoint="/",fstype!~"tmpfs\|overlay"} / node_filesystem_size_bytes{mountpoint="/",fstype!~"tmpfs\|overlay"}) * 100 * on(instance) group_left(nodename) node_uname_info{nodename=~"k8s-worker.*"})` |
| 컨트롤 플레인 | 컨트롤 플레인 수집 상태 | stat | prometheus | `min by (job) (up{job=~"apiserver\|kube-scheduler\|kube-controller-manager\|coredns\|kubelet\|kube-state-metrics"})` |
| 컨트롤 플레인 | API server 요청 (응답 코드별) | timeseries | prometheus | `sum by (code) (rate(apiserver_request_total[$__rate_interval]))` |
| 컨트롤 플레인 | API server 지연 p99 (verb별) | timeseries | prometheus | `histogram_quantile(0.99, sum by (le, verb) (rate(apiserver_request_sli_duration_seconds_bucket{verb!~"WATCH\|CONNECT"}[$__rate_interval])))` |
| 컨트롤 플레인 | CoreDNS 응답 (rcode별) | timeseries | prometheus | `sum by (rcode) (rate(coredns_dns_responses_total[$__rate_interval]))` |
| 모니터링 스택 | 수집 실패 Target | table | prometheus | `up == 0` |
| 모니터링 스택 | Prometheus 시계열 수 | stat | prometheus | `sum(prometheus_tsdb_head_series)` |
| 모니터링 스택 | Prometheus 블록 크기 | stat | prometheus | `sum(prometheus_tsdb_storage_blocks_bytes)` |
| 모니터링 스택 | Alertmanager 전송 실패 (1h) | stat | prometheus | `sum(increase(alertmanager_notifications_failed_total[1h])) or vector(0)` |
| 모니터링 스택 | 수집 샘플 / 초 | timeseries | prometheus | `sum(rate(prometheus_tsdb_head_samples_appended_total[$__rate_interval]))` |
| 모니터링 스택 | Loki 수신량 | timeseries | prometheus | `sum(rate(loki_distributor_bytes_received_total[$__rate_interval]))` |
| 모니터링 스택 | Alloy → Loki 전송 / 드롭 | timeseries | prometheus | `sum(rate(loki_write_sent_entries_total[$__rate_interval]))`<br>`sum(rate(loki_write_dropped_entries_total[$__rate_interval]))` |
| 로그 | Namespace별 오류 로그 수 | timeseries | loki | `` sum by (namespace) (count_over_time({namespace=~"$namespace"} \|~ `(?i)(error\|exception\|fatal\|panic)` !~ `(?i)level"?[=:]"?(info\|debug)` [$__interval])) `` |
| 로그 | 오류 로그 | logs | loki | `` {namespace=~"$namespace"} \|~ `(?i)(error\|exception\|fatal\|panic)` !~ `(?i)level"?[=:]"?(info\|debug)` `` |

## 02 · 클러스터 · 플랫폼 서비스

- uid: `homelab-platform-services`
- 파일: `json/02-cluster/platform-services.json`

| 변수 | 유형 | 값 / 쿼리 |
| --- | --- | --- |
| `datasource` | datasource | `prometheus` |
| `loki` | datasource | `loki` |
| `pg_namespace` | query | `label_values(cnpg_collector_up, namespace)` |

| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |
| --- | --- | --- | --- | --- |
| OpenBao | 수집 | stat | prometheus | `max(up{namespace="openbao"})` |
| OpenBao | Seal 상태 | stat | prometheus | `(max(vault_core_unsealed) and on() (max(up{namespace="openbao"}) == 1)) or on() (max(up{namespace="openbao"}) * 0)` |
| OpenBao | Active 노드 | stat | prometheus | `max(vault_core_active)` |
| OpenBao | 활성 lease | stat | prometheus | `sum(vault_expire_num_leases)` |
| OpenBao | 요청 평균 지연 | stat | prometheus | `sum(increase(vault_core_handle_request_sum[5m])) / (sum(increase(vault_core_handle_request_count[5m])) > 0)` |
| OpenBao | 로그인 / 분 | stat | prometheus | `sum(rate(vault_core_handle_login_request_count[5m])) * 60` |
| OpenBao 상세 | 요청 처리량 | timeseries | prometheus | `sum(rate(vault_core_handle_request_count[$__rate_interval]))`<br>`sum(rate(vault_core_handle_login_request_count[$__rate_interval]))` |
| OpenBao 상세 | 요청 평균 지연 | timeseries | prometheus | `sum(increase(vault_core_handle_request_sum[$__rate_interval])) / (sum(increase(vault_core_handle_request_count[$__rate_interval])) > 0)`<br>`sum(increase(vault_core_handle_login_request_sum[$__rate_interval])) / (sum(increase(vault_core_handle_login_request_count[$__rate_interval])) > 0)` |
| OpenBao 상세 | 스토리지(barrier) 평균 지연 | timeseries | prometheus | `sum(increase(vault_barrier_get_sum[$__rate_interval])) / (sum(increase(vault_barrier_get_count[$__rate_interval])) > 0)`<br>`sum(increase(vault_barrier_put_sum[$__rate_interval])) / (sum(increase(vault_barrier_put_count[$__rate_interval])) > 0)` |
| OpenBao 상세 | OpenBao 로그 (경고 이상) | logs | loki | `` {namespace="openbao"} \|~ `(?i)(\[warn\|\[error\|permission denied\|sealed)` `` |
| Garage (S3) | 수집 | stat | prometheus | `max(up{namespace="garage"})` |
| Garage (S3) | 클러스터 정상 | stat | prometheus | `min(cluster_healthy)` |
| Garage (S3) | 요청 처리 가능 | stat | prometheus | `min(cluster_available)` |
| Garage (S3) | 오류 블록 | stat | prometheus | `max(block_resync_errored_blocks)` |
| Garage (S3) | data 디스크 | stat | prometheus | `max((1 - garage_local_disk_avail{volume="data"} / garage_local_disk_total{volume="data"}) * 100)` |
| Garage (S3) | metadata 디스크 | stat | prometheus | `max((1 - garage_local_disk_avail{volume="metadata"} / garage_local_disk_total{volume="metadata"}) * 100)` |
| Garage 상세 | S3 요청 (endpoint별) | timeseries | prometheus | `sum by (api_endpoint) (rate(api_s3_request_counter[$__rate_interval]))` |
| Garage 상세 | S3 오류 (endpoint · 상태) | timeseries | prometheus | `sum by (api_endpoint, status_code) (rate(api_s3_error_counter[$__rate_interval]))` |
| Garage 상세 | S3 지연 p95 (endpoint별) | timeseries | prometheus | `histogram_quantile(0.95, sum by (le, api_endpoint) (rate(api_s3_request_duration_bucket[$__rate_interval])))` |
| Garage 상세 | 공개 이미지(web endpoint) 요청 | timeseries | prometheus | `sum(rate(web_request_counter[$__rate_interval]))`<br>`sum by (status_code) (rate(web_error_counter[$__rate_interval]))` |
| Garage 상세 | 블록 읽기/쓰기 | timeseries | prometheus | `sum(rate(block_bytes_read[$__rate_interval]))`<br>`sum(rate(block_bytes_written[$__rate_interval]))` |
| Garage 상세 | Resync 큐 | timeseries | prometheus | `max(block_resync_queue_length)`<br>`max(block_resync_errored_blocks)` |
| Garage 상세 | Garage 로그 (경고 이상) | logs | loki | `` {namespace="garage", container="garage"} \|~ `(?i)( WARN \| ERROR \|error)` `` |
| PostgreSQL (CloudNativePG) | 인스턴스 | stat | prometheus | `min by (namespace) (cnpg_collector_up{namespace=~"$pg_namespace"})` |
| PostgreSQL (CloudNativePG) | 커넥션 사용률 | stat | prometheus | `max by (namespace) (sum by (namespace, pod) (cnpg_backends_total{namespace=~"$pg_namespace"}) / on(namespace, pod) max by (namespace, pod) (cnpg_pg_settings_setting{name="max_connections",namespace=~"$pg_namespace"})) * 100` |
| PostgreSQL (CloudNativePG) | DB 크기 | stat | prometheus | `sum by (namespace) (max by (namespace, datname) (cnpg_pg_database_size_bytes{namespace=~"$pg_namespace"}))` |
| PostgreSQL (CloudNativePG) | Deadlock (1h) | stat | prometheus | `round(sum(increase(cnpg_pg_stat_database_deadlocks{namespace=~"$pg_namespace"}[1h]))) or vector(0)` |
| PostgreSQL (CloudNativePG) | 커넥션 (상태별) | timeseries | prometheus | `sum by (namespace, state) (cnpg_backends_total{namespace=~"$pg_namespace"})` |
| PostgreSQL (CloudNativePG) | 트랜잭션 / 초 (DB별) | timeseries | prometheus | `sum by (namespace, datname) (rate(cnpg_pg_stat_database_xact_commit{datname!~"template.*\|postgres",namespace=~"$pg_namespace"}[$__rate_interval]))`<br>`sum by (namespace, datname) (rate(cnpg_pg_stat_database_xact_rollback{datname!~"template.*\|postgres",namespace=~"$pg_namespace"}[$__rate_interval]))` |
| PostgreSQL (CloudNativePG) | DB 크기 (DB별) | timeseries | prometheus | `max by (namespace, datname) (cnpg_pg_database_size_bytes{datname!~"template.*",namespace=~"$pg_namespace"})` |
| External Secrets | Ready ExternalSecret | stat | prometheus | `count(externalsecret_status_condition{condition="Ready",status="True"} == 1) or vector(0)` |
| External Secrets | 동기화 실패 | stat | prometheus | `count(externalsecret_status_condition{condition="Ready",status="False"} == 1) or vector(0)` |
| External Secrets | 동기화 실패 ExternalSecret | table | prometheus | `externalsecret_status_condition{condition="Ready",status="False"} == 1` |
| External Secrets | OpenBao API 호출 (결과별) | timeseries | prometheus | `sum by (provider, call, status) (rate(externalsecret_provider_api_calls_count[$__rate_interval]))` |
| External Secrets | 동기화 오류 (ExternalSecret별) | timeseries | prometheus | `sum by (namespace, name) (rate(externalsecret_sync_calls_error[$__rate_interval]))` |

## 03 · 애플리케이션

- uid: `homelab-application`
- 파일: `json/03-application/application.json`

| 변수 | 유형 | 값 / 쿼리 |
| --- | --- | --- |
| `datasource` | datasource | `prometheus` |
| `loki` | datasource | `loki` |
| `namespace` | query | `label_values(kube_pod_info, namespace)` |
| `pod` | query | `label_values(kube_pod_info{namespace="$namespace"}, pod)` |
| `service` | query | `label_values(traefik_service_requests_total{service=~".*$namespace.*"}, service)` |
| `search` | textbox | `-` |

| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |
| --- | --- | --- | --- | --- |
| 상태 | Ready Pod | stat | prometheus | `sum(kube_pod_status_ready{condition="true",namespace="$namespace"}) or vector(0)` |
| 상태 | Not Ready Pod | stat | prometheus | `sum(kube_pod_status_ready{condition="false",namespace="$namespace"}) or vector(0)` |
| 상태 | 요청 / 초 | stat | prometheus | `sum(rate(traefik_service_requests_total{service=~"$service"}[5m]))` |
| 상태 | 5xx 비율 | stat | prometheus | `(sum(rate(traefik_service_requests_total{code=~"5..",service=~"$service"}[5m])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[5m]))` |
| 상태 | p95 지연 | stat | prometheus | `histogram_quantile(0.95, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[5m])))` |
| 상태 | 재시작 (24h) | stat | prometheus | `round(sum(increase(kube_pod_container_status_restarts_total{namespace="$namespace"}[24h]))) or vector(0)` |
| 트래픽 (RED · Traefik 기준) | 요청 (응답 코드별) | timeseries | prometheus | `sum by (code) (rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))` |
| 트래픽 (RED · Traefik 기준) | 오류 비율 | timeseries | prometheus | `(sum(rate(traefik_service_requests_total{code=~"5..",service=~"$service"}[$__rate_interval])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))`<br>`(sum(rate(traefik_service_requests_total{code=~"4..",service=~"$service"}[$__rate_interval])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))` |
| 트래픽 (RED · Traefik 기준) | 지연 (분위수) | timeseries | prometheus | `histogram_quantile(0.5, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))`<br>`histogram_quantile(0.95, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))`<br>`histogram_quantile(0.99, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))` |
| Pod 리소스 | CPU 사용량 (Pod별) | timeseries | prometheus | `sum by (pod) (rate(container_cpu_usage_seconds_total{container!="",image!="",namespace="$namespace",pod=~"$pod"}[$__rate_interval]))`<br>`max(kube_pod_container_resource_limits{resource="cpu",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_requests{resource="cpu",namespace="$namespace",pod=~"$pod"})` |
| Pod 리소스 | 메모리 사용량 (Pod별) | timeseries | prometheus | `sum by (pod) (container_memory_working_set_bytes{container!="",image!="",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_limits{resource="memory",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_requests{resource="memory",namespace="$namespace",pod=~"$pod"})` |
| Pod 리소스 | 네트워크 (Pod별) | timeseries | prometheus | `sum by (pod) (rate(container_network_receive_bytes_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))`<br>`sum by (pod) (rate(container_network_transmit_bytes_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| Pod 리소스 | 재시작 | timeseries | prometheus | `sum by (pod, container) (increase(kube_pod_container_status_restarts_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring · Jira) | JVM heap 사용량 / 최대 | timeseries | prometheus | `sum by (pod) ({__name__=~"jvm_memory_used_bytes\|jvm_memory_bytes_used",area="heap",namespace="$namespace",pod=~"$pod"})`<br>`sum by (pod) ({__name__=~"jvm_memory_max_bytes\|jvm_memory_bytes_max",area="heap",namespace="$namespace",pod=~"$pod"} > 0)` |
| 런타임 (JVM · Spring · Jira) | GC에 쓴 시간 비율 | timeseries | prometheus | `sum by (pod) (rate({__name__=~"jvm_gc_pause_seconds_sum\|jvm_gc_collection_seconds_sum",namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring · Jira) | JVM 스레드 | timeseries | prometheus | `sum by (pod) ({__name__=~"jvm_threads_live_threads\|jvm_threads_current",namespace="$namespace",pod=~"$pod"})` |
| 런타임 (JVM · Spring · Jira) | HTTP 요청 (Spring, 상태별) | timeseries | prometheus | `sum by (status) (rate(http_server_requests_seconds_count{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring · Jira) | 평균 응답 시간 Top 10 URI (Spring) | timeseries | prometheus | `topk(10, sum by (uri) (rate(http_server_requests_seconds_sum{uri!~"/actuator.*",namespace="$namespace",pod=~"$pod"}[$__rate_interval])) / sum by (uri) (rate(http_server_requests_seconds_count{uri!~"/actuator.*",namespace="$namespace",pod=~"$pod"}[$__rate_interval])))` |
| 런타임 (JVM · Spring · Jira) | DB 커넥션 풀 | timeseries | prometheus | `sum by (__name__, pod) ({__name__=~"hikaricp_connections_(active\|max\|pending)\|(?i).*basicdatasource_(numactive\|maxtotal)",namespace="$namespace",pod=~"$pod"})` |
| 런타임 (JVM · Spring · Jira) | Tomcat 스레드 | timeseries | prometheus | `sum by (__name__, pod) ({__name__=~"tomcat_threads_(busy_threads\|config_max_threads)\|(?i)catalina_threadpool_(currentthreadsbusy\|maxthreads)",namespace="$namespace",pod=~"$pod"})` |
| 런타임 (JVM · Spring · Jira) | Jira 내부 이벤트 Top 10 (Jira 전용) | timeseries | prometheus | `topk(10, sum by (category00, category01) (rate(com_atlassian_jira_metrics_Count{namespace="$namespace",pod=~"$pod"}[$__rate_interval])))` |
| 로그 | 로그 레벨별 건수 | timeseries | loki | `` sum(count_over_time({namespace="$namespace",pod=~"$pod"} \|~ `(?i)\b(error\|fatal)\b` [$__interval])) ``<br>`` sum(count_over_time({namespace="$namespace",pod=~"$pod"} \|~ `(?i)\bwarn(ing)?\b` [$__interval])) `` |
| 로그 | 로그 | logs | loki | `` {namespace="$namespace",pod=~"$pod"} \|~ `(?i)$search` `` |

## api-common-dev

- uid: `common-backend-api-common-dev`
- 파일: `json/10-common-backend/api-common-dev.json`

| 변수 | 유형 | 값 / 쿼리 |
| --- | --- | --- |
| `datasource` | datasource | `prometheus` |
| `loki` | datasource | `loki` |
| `namespace` | constant | `api-common-dev` |
| `pod` | query | `label_values(kube_pod_info{namespace="$namespace"}, pod)` |
| `service` | query | `label_values(traefik_service_requests_total{service=~".*$namespace.*"}, service)` |
| `search` | textbox | `-` |

| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |
| --- | --- | --- | --- | --- |
| 상태 | Ready Pod | stat | prometheus | `sum(kube_pod_status_ready{condition="true",namespace="$namespace"}) or vector(0)` |
| 상태 | Not Ready Pod | stat | prometheus | `sum(kube_pod_status_ready{condition="false",namespace="$namespace"}) or vector(0)` |
| 상태 | 요청 / 초 | stat | prometheus | `sum(rate(traefik_service_requests_total{service=~"$service"}[5m]))` |
| 상태 | 5xx 비율 | stat | prometheus | `(sum(rate(traefik_service_requests_total{code=~"5..",service=~"$service"}[5m])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[5m]))` |
| 상태 | p95 지연 | stat | prometheus | `histogram_quantile(0.95, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[5m])))` |
| 상태 | 재시작 (24h) | stat | prometheus | `round(sum(increase(kube_pod_container_status_restarts_total{namespace="$namespace"}[24h]))) or vector(0)` |
| 트래픽 (RED · Traefik 기준) | 요청 (응답 코드별) | timeseries | prometheus | `sum by (code) (rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))` |
| 트래픽 (RED · Traefik 기준) | 오류 비율 | timeseries | prometheus | `(sum(rate(traefik_service_requests_total{code=~"5..",service=~"$service"}[$__rate_interval])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))`<br>`(sum(rate(traefik_service_requests_total{code=~"4..",service=~"$service"}[$__rate_interval])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))` |
| 트래픽 (RED · Traefik 기준) | 지연 (분위수) | timeseries | prometheus | `histogram_quantile(0.5, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))`<br>`histogram_quantile(0.95, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))`<br>`histogram_quantile(0.99, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))` |
| Pod 리소스 | CPU 사용량 (Pod별) | timeseries | prometheus | `sum by (pod) (rate(container_cpu_usage_seconds_total{container!="",image!="",namespace="$namespace",pod=~"$pod"}[$__rate_interval]))`<br>`max(kube_pod_container_resource_limits{resource="cpu",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_requests{resource="cpu",namespace="$namespace",pod=~"$pod"})` |
| Pod 리소스 | 메모리 사용량 (Pod별) | timeseries | prometheus | `sum by (pod) (container_memory_working_set_bytes{container!="",image!="",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_limits{resource="memory",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_requests{resource="memory",namespace="$namespace",pod=~"$pod"})` |
| Pod 리소스 | 네트워크 (Pod별) | timeseries | prometheus | `sum by (pod) (rate(container_network_receive_bytes_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))`<br>`sum by (pod) (rate(container_network_transmit_bytes_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| Pod 리소스 | 재시작 | timeseries | prometheus | `sum by (pod, container) (increase(kube_pod_container_status_restarts_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring) | JVM heap 사용량 / 최대 | timeseries | prometheus | `sum by (pod) ({__name__=~"jvm_memory_used_bytes\|jvm_memory_bytes_used",area="heap",namespace="$namespace",pod=~"$pod"})`<br>`sum by (pod) ({__name__=~"jvm_memory_max_bytes\|jvm_memory_bytes_max",area="heap",namespace="$namespace",pod=~"$pod"} > 0)` |
| 런타임 (JVM · Spring) | GC에 쓴 시간 비율 | timeseries | prometheus | `sum by (pod) (rate({__name__=~"jvm_gc_pause_seconds_sum\|jvm_gc_collection_seconds_sum",namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring) | JVM 스레드 | timeseries | prometheus | `sum by (pod) ({__name__=~"jvm_threads_live_threads\|jvm_threads_current",namespace="$namespace",pod=~"$pod"})` |
| 런타임 (JVM · Spring) | HTTP 요청 (Spring, 상태별) | timeseries | prometheus | `sum by (status) (rate(http_server_requests_seconds_count{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring) | 평균 응답 시간 Top 10 URI (Spring) | timeseries | prometheus | `topk(10, sum by (uri) (rate(http_server_requests_seconds_sum{uri!~"/actuator.*",namespace="$namespace",pod=~"$pod"}[$__rate_interval])) / sum by (uri) (rate(http_server_requests_seconds_count{uri!~"/actuator.*",namespace="$namespace",pod=~"$pod"}[$__rate_interval])))` |
| 런타임 (JVM · Spring) | DB 커넥션 풀 | timeseries | prometheus | `sum by (__name__, pod) ({__name__=~"hikaricp_connections_(active\|max\|pending)\|(?i).*basicdatasource_(numactive\|maxtotal)",namespace="$namespace",pod=~"$pod"})` |
| 런타임 (JVM · Spring) | Tomcat 스레드 | timeseries | prometheus | `sum by (__name__, pod) ({__name__=~"tomcat_threads_(busy_threads\|config_max_threads)\|(?i)catalina_threadpool_(currentthreadsbusy\|maxthreads)",namespace="$namespace",pod=~"$pod"})` |
| 로그 | 로그 레벨별 건수 | timeseries | loki | `` sum(count_over_time({namespace="$namespace",pod=~"$pod"} \|~ `(?i)\b(error\|fatal)\b` [$__interval])) ``<br>`` sum(count_over_time({namespace="$namespace",pod=~"$pod"} \|~ `(?i)\bwarn(ing)?\b` [$__interval])) `` |
| 로그 | 로그 | logs | loki | `` {namespace="$namespace",pod=~"$pod"} \|~ `(?i)$search` `` |

## api-common-prod

- uid: `common-backend-api-common-prod`
- 파일: `json/10-common-backend/api-common-prod.json`

| 변수 | 유형 | 값 / 쿼리 |
| --- | --- | --- |
| `datasource` | datasource | `prometheus` |
| `loki` | datasource | `loki` |
| `namespace` | constant | `api-common-prod` |
| `pod` | query | `label_values(kube_pod_info{namespace="$namespace"}, pod)` |
| `service` | query | `label_values(traefik_service_requests_total{service=~".*$namespace.*"}, service)` |
| `search` | textbox | `-` |

| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |
| --- | --- | --- | --- | --- |
| 상태 | Ready Pod | stat | prometheus | `sum(kube_pod_status_ready{condition="true",namespace="$namespace"}) or vector(0)` |
| 상태 | Not Ready Pod | stat | prometheus | `sum(kube_pod_status_ready{condition="false",namespace="$namespace"}) or vector(0)` |
| 상태 | 요청 / 초 | stat | prometheus | `sum(rate(traefik_service_requests_total{service=~"$service"}[5m]))` |
| 상태 | 5xx 비율 | stat | prometheus | `(sum(rate(traefik_service_requests_total{code=~"5..",service=~"$service"}[5m])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[5m]))` |
| 상태 | p95 지연 | stat | prometheus | `histogram_quantile(0.95, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[5m])))` |
| 상태 | 재시작 (24h) | stat | prometheus | `round(sum(increase(kube_pod_container_status_restarts_total{namespace="$namespace"}[24h]))) or vector(0)` |
| 트래픽 (RED · Traefik 기준) | 요청 (응답 코드별) | timeseries | prometheus | `sum by (code) (rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))` |
| 트래픽 (RED · Traefik 기준) | 오류 비율 | timeseries | prometheus | `(sum(rate(traefik_service_requests_total{code=~"5..",service=~"$service"}[$__rate_interval])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))`<br>`(sum(rate(traefik_service_requests_total{code=~"4..",service=~"$service"}[$__rate_interval])) or vector(0)) / sum(rate(traefik_service_requests_total{service=~"$service"}[$__rate_interval]))` |
| 트래픽 (RED · Traefik 기준) | 지연 (분위수) | timeseries | prometheus | `histogram_quantile(0.5, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))`<br>`histogram_quantile(0.95, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))`<br>`histogram_quantile(0.99, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))` |
| Pod 리소스 | CPU 사용량 (Pod별) | timeseries | prometheus | `sum by (pod) (rate(container_cpu_usage_seconds_total{container!="",image!="",namespace="$namespace",pod=~"$pod"}[$__rate_interval]))`<br>`max(kube_pod_container_resource_limits{resource="cpu",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_requests{resource="cpu",namespace="$namespace",pod=~"$pod"})` |
| Pod 리소스 | 메모리 사용량 (Pod별) | timeseries | prometheus | `sum by (pod) (container_memory_working_set_bytes{container!="",image!="",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_limits{resource="memory",namespace="$namespace",pod=~"$pod"})`<br>`max(kube_pod_container_resource_requests{resource="memory",namespace="$namespace",pod=~"$pod"})` |
| Pod 리소스 | 네트워크 (Pod별) | timeseries | prometheus | `sum by (pod) (rate(container_network_receive_bytes_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))`<br>`sum by (pod) (rate(container_network_transmit_bytes_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| Pod 리소스 | 재시작 | timeseries | prometheus | `sum by (pod, container) (increase(kube_pod_container_status_restarts_total{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring) | JVM heap 사용량 / 최대 | timeseries | prometheus | `sum by (pod) ({__name__=~"jvm_memory_used_bytes\|jvm_memory_bytes_used",area="heap",namespace="$namespace",pod=~"$pod"})`<br>`sum by (pod) ({__name__=~"jvm_memory_max_bytes\|jvm_memory_bytes_max",area="heap",namespace="$namespace",pod=~"$pod"} > 0)` |
| 런타임 (JVM · Spring) | GC에 쓴 시간 비율 | timeseries | prometheus | `sum by (pod) (rate({__name__=~"jvm_gc_pause_seconds_sum\|jvm_gc_collection_seconds_sum",namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring) | JVM 스레드 | timeseries | prometheus | `sum by (pod) ({__name__=~"jvm_threads_live_threads\|jvm_threads_current",namespace="$namespace",pod=~"$pod"})` |
| 런타임 (JVM · Spring) | HTTP 요청 (Spring, 상태별) | timeseries | prometheus | `sum by (status) (rate(http_server_requests_seconds_count{namespace="$namespace",pod=~"$pod"}[$__rate_interval]))` |
| 런타임 (JVM · Spring) | 평균 응답 시간 Top 10 URI (Spring) | timeseries | prometheus | `topk(10, sum by (uri) (rate(http_server_requests_seconds_sum{uri!~"/actuator.*",namespace="$namespace",pod=~"$pod"}[$__rate_interval])) / sum by (uri) (rate(http_server_requests_seconds_count{uri!~"/actuator.*",namespace="$namespace",pod=~"$pod"}[$__rate_interval])))` |
| 런타임 (JVM · Spring) | DB 커넥션 풀 | timeseries | prometheus | `sum by (__name__, pod) ({__name__=~"hikaricp_connections_(active\|max\|pending)\|(?i).*basicdatasource_(numactive\|maxtotal)",namespace="$namespace",pod=~"$pod"})` |
| 런타임 (JVM · Spring) | Tomcat 스레드 | timeseries | prometheus | `sum by (__name__, pod) ({__name__=~"tomcat_threads_(busy_threads\|config_max_threads)\|(?i)catalina_threadpool_(currentthreadsbusy\|maxthreads)",namespace="$namespace",pod=~"$pod"})` |
| 로그 | 로그 레벨별 건수 | timeseries | loki | `` sum(count_over_time({namespace="$namespace",pod=~"$pod"} \|~ `(?i)\b(error\|fatal)\b` [$__interval])) ``<br>`` sum(count_over_time({namespace="$namespace",pod=~"$pod"} \|~ `(?i)\bwarn(ing)?\b` [$__interval])) `` |
| 로그 | 로그 | logs | loki | `` {namespace="$namespace",pod=~"$pod"} \|~ `(?i)$search` `` |
