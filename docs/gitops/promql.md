# PromQL·LogQL 정리

홈랩 대시보드와 알림 rule에서 쓰는 PromQL 문법을 실제 쿼리 기준으로 정리한다. 대시보드별 쿼리 목록은
[대시보드 지표와 수집 구성](dashboard-metrics.md), 구성 배경은 [Observability](observability.md)를 참고한다.
Grafana Explore에서 데이터소스를 Prometheus로 고르고 아래 예시를 그대로 붙여 넣어 확인할 수 있다.

## 데이터 모델

Prometheus의 시계열은 **metric 이름 + label 집합**으로 구분되고, 30초마다 `(timestamp, 값)` 샘플이 쌓인다.

```text
node_cpu_seconds_total{instance="10.0.0.11:9100", job="node-exporter", cpu="0", mode="idle"}  123456.7
└─ metric 이름 ─────┘ └─ label ─────────────────────────────────────────────────────┘  └ 값 ┘
```

| metric 타입 | 의미 | 이름 관례 | 쓰는 함수 | 예 |
| --- | --- | --- | --- | --- |
| Counter | 계속 증가만 하는 누적값. 재시작하면 0부터 | `_total`, `_count`, `_sum` | `rate`, `increase` | `traefik_service_requests_total` |
| Gauge | 오르내리는 현재값 | - | 그대로, `avg_over_time`, `predict_linear` | `node_memory_MemAvailable_bytes` |
| Histogram | 구간(`le`)별 누적 개수 + `_sum`, `_count` | `_bucket` | `histogram_quantile` | `traefik_service_request_duration_seconds_bucket` |
| Summary | exporter가 계산한 분위수 | `{quantile="0.99"}` | 그대로 조회 | `vault_core_handle_request{quantile="0.99"}` |

Counter 원본값은 거의 의미가 없다. 항상 `rate`나 `increase`로 구간 변화량을 본다.

## Selector

### label matcher

| 연산자 | 의미 | 예 |
| --- | --- | --- |
| `=` | 같음 | `up{namespace="openbao"}` |
| `!=` | 다름 | `kube_pod_container_status_last_terminated_reason{reason!="Completed"}` |
| `=~` | 정규식 일치 (전체 일치) | `kube_pod_status_phase{phase=~"Pending\|Failed\|Unknown"}` |
| `!~` | 정규식 불일치 | `traefik_service_requests_total{service!~".*@internal"}` |

- 정규식은 문자열 전체와 맞아야 한다. `namespace=~"api"`는 `api-common-dev`와 맞지 않고 `"api-.*"`로 써야 한다.
- `container!=""`, `image!=""`는 cAdvisor의 Pod 합계·pause 컨테이너 시계열을 빼서 이중 집계를 막는다.
- metric 이름도 label(`__name__`)이라 이름 여러 개를 한 번에 고를 수 있다. 애플리케이션 대시보드는
  Micrometer와 JMX exporter 이름을 같이 조회한다.

```promql
{__name__=~"jvm_memory_used_bytes|jvm_memory_bytes_used", area="heap", namespace="$namespace"}
```

### instant vector와 range vector

| 구분 | 형태 | 결과 | 쓰는 곳 |
| --- | --- | --- | --- |
| instant vector | `up` | 시계열마다 현재 값 하나 | 그래프, 비교, 집계 |
| range vector | `up[5m]` | 시계열마다 최근 5분 샘플 목록 | `rate`, `increase`, `*_over_time`, `predict_linear`의 입력 |

range vector는 그대로 그릴 수 없고 함수로 instant vector로 바꿔야 한다.
시간 단위는 `s`, `m`, `h`, `d`, `w`를 쓰고 `1h30m`처럼 이어 쓸 수 있다.

## 자주 쓰는 함수

### rate, increase, irate

```promql
# 초당 요청 수 (Counter → 초당 증가율)
sum(rate(traefik_entrypoint_requests_total[5m]))

# 최근 1시간 재시작 횟수 (Counter → 구간 증가량)
round(sum(increase(kube_pod_container_status_restarts_total[1h])))
```

- `rate(x[5m])`는 5분 구간의 **초당 평균 증가율**, `increase(x[1h])`는 1시간 **증가량**(`rate × 구간 초`)이다.
  Counter가 재시작으로 0이 되어도 리셋을 감지해 보정한다.
- `increase`는 외삽 때문에 정수 Counter에도 소수가 나온다. 개수로 보여줄 때 `round()`를 씌운다.
- `irate`는 마지막 두 샘플만 써서 순간값이 튀므로 대시보드와 알림에서는 쓰지 않는다.
- **`rate` 다음에 `sum`** 순서로 쓴다. `sum` 다음에 `rate`를 쓰면 Pod 재시작 때 Counter 리셋을 감지하지 못한다.
- 구간은 scrape 주기(30초)의 4배 이상으로 잡는다. 대시보드에서는 Grafana의 `$__rate_interval`을 쓴다.

### 집계 연산자

```promql
sum by (namespace) (rate(container_cpu_usage_seconds_total{container!="",image!=""}[5m]))
max by (nodename) (...)
count(up == 0)
topk(10, ...)
```

| 연산자 | 의미 |
| --- | --- |
| `sum`, `avg`, `min`, `max`, `count` | 합계, 평균, 최소, 최대, 개수 |
| `topk(k, …)`, `bottomk(k, …)` | 값이 큰(작은) k개 시계열 |
| `by (label, …)` | 지정한 label만 남기고 묶는다 |
| `without (label, …)` | 지정한 label만 빼고 묶는다 |

`by`를 빠뜨리면 모든 시계열이 하나로 합쳐진다. 표 패널처럼 행이 필요한 곳에서는 `by`에 행 구분 label을 넣는다.

### 히스토그램 분위수

```promql
histogram_quantile(0.95,
  sum by (le, service) (rate(traefik_service_request_duration_seconds_bucket[5m])))
```

- `_bucket`을 `rate`로 바꾼 뒤 **`le` label을 남기고** 집계한 결과를 넣는다. `le`가 빠지면 계산할 수 없다.
- 결과는 bucket 경계 사이를 선형 보간한 추정값이다. bucket이 듬성듬성하면 실제와 차이가 난다.
- 요청이 0이면 `NaN`이 나온다. 대시보드에서 `요청 없음`으로 표시하는 이유다.
- Summary(`vault_core_handle_request{quantile="0.99"}`)는 이미 계산된 값이라 Pod 간 평균을 내면 안 된다.
  여기서는 `max`로 가장 나쁜 값을 본다.

### 시간 관련 함수

| 함수 | 예 | 의미 |
| --- | --- | --- |
| `time()` | `certmanager_certificate_expiration_timestamp_seconds - time()` | 현재 시각(epoch 초). 만료까지 남은 초 |
| `predict_linear(v[6h], 86400)` | `predict_linear(node_filesystem_avail_bytes[6h], 24 * 3600)` | 최근 6시간 추세로 24시간 뒤 값을 예측 |
| `avg_over_time`, `max_over_time` | `max_over_time(up[1h])` | 구간 안 Gauge의 평균·최대 |
| `absent(v)` | `absent(vault_core_unsealed)` | 시계열이 없으면 1. 수집 자체가 끊긴 것을 잡을 때 |

## 이항 연산과 vector matching

### 비교 연산은 필터다

```promql
up == 0                          # 값이 0인 시계열만 남긴다 (bool이 아님)
kube_pod_container_status_waiting_reason > 0
up == bool 0                     # bool을 붙이면 0/1로 바꾼다
```

비교 결과가 없으면 시계열 자체가 사라진다. 그래서 `count(up == 0)`은 실패 target이 없을 때 빈 결과가
나오고, 대시보드는 `or vector(0)`을 붙여 0을 표시한다.

### 두 vector 사이 연산

양쪽에서 **label 집합이 완전히 같은** 시계열끼리 짝을 짓는다. label이 다르면 `on`, `ignoring`으로 기준을
정하고, 한쪽이 여러 개와 짝을 이루면 `group_left`, `group_right`를 쓴다.

```promql
# node-exporter에는 IP(instance)만 있어 node_uname_info의 nodename을 붙인다 (many-to-one)
(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100
  * on(instance) group_left(nodename) node_uname_info

# 컨테이너 메모리 사용량 ÷ 같은 컨테이너의 limit
container_memory_working_set_bytes{container!=""}
  / on(namespace, pod, container) group_left()
  max by (namespace, pod, container) (kube_pod_container_resource_limits{resource="memory"})
```

| 문법 | 의미 |
| --- | --- |
| `on(a, b)` | a, b label만 맞으면 짝을 짓는다 |
| `ignoring(a)` | a label은 빼고 비교한다 |
| `group_left(x)` | 왼쪽이 여러 개(many), 오른쪽이 하나(one). 오른쪽의 x label을 결과에 붙인다 |
| `group_right(x)` | 반대 방향 |

`many-to-many matching not allowed` 오류가 나면 오른쪽을 `max by (…)`로 먼저 줄여 한 쪽이 유일하게 만든다.

### 논리 연산

| 연산 | 예 | 의미 |
| --- | --- | --- |
| `or` | `sum(…) or vector(0)` | 왼쪽에 없는 시계열을 오른쪽에서 채운다 |
| `and` | `max(vault_core_unsealed) and on() (max(up{namespace="openbao"}) == 1)` | 오른쪽에도 있는 경우만 남긴다. 수집 중일 때만 seal 상태를 보여준다 |
| `unless` | `a unless b` | 오른쪽에 있는 것은 뺀다 |

`on()`처럼 빈 label 목록을 주면 label과 관계없이 짝을 짓는다. 집계 결과처럼 label이 없는 값끼리 연산할 때 쓴다.

## Grafana에서 쓰는 변수

| 변수 | 의미 | 예 |
| --- | --- | --- |
| `$__rate_interval` | scrape 주기와 화면 해상도를 고려한 `rate` 구간. scrape 주기의 4배 이상으로 잡힌다 | `rate(x[$__rate_interval])` |
| `$__interval` | 화면 한 점이 차지하는 시간. LogQL `count_over_time`에 사용 | `count_over_time({…}[$__interval])` |
| `$namespace`, `$node`, `$service` | 대시보드 변수 | `namespace=~"$namespace"` |
| `label_values(metric, label)` | 변수 목록을 만드는 쿼리 | `label_values(kube_pod_info{namespace="$namespace"}, pod)` |

- 다중 선택이나 `All`이 가능한 변수는 `=~`로 받는다. `=`로 쓰면 값이 `a|b`처럼 들어와 일치하는 시계열이 없다.
- stat 패널에서 고정 구간(`[5m]`)을 쓴 곳은 화면 범위와 관계없이 "최근 5분" 값을 보여주려는 것이다.

## 대시보드 쿼리 패턴

| 패턴 | 쿼리 | 쓰는 곳 |
| --- | --- | --- |
| 사용률 % | `(1 - avail / total) * 100` | CPU, 메모리, 디스크, Garage volume |
| CPU 사용률 | `(1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[…]))) * 100` | 노드 CPU |
| 오류 비율 | `(sum(rate(x{code=~"5.."}[5m])) or vector(0)) / sum(rate(x[5m]))` | Traefik 5xx |
| 문제 목록 | `sum by (namespace, pod, …) (…) > 0` | 비정상 Pod, 재시작, 대기 사유 |
| 원하는 값과 실제 값 비교 | `kube_deployment_spec_replicas != kube_deployment_status_replicas_available` | Replica 불일치 |
| 할당률 | `sum by (node) (requests) / sum by (node) (allocatable) * 100` | 노드 requests 할당률 |
| 수집 여부 | `max(up{namespace="garage"})` | 플랫폼 서비스 수집 상태 |

## LogQL 기본

Loki 로그 패널은 LogQL을 쓴다. label로 stream을 고른 뒤 본문을 걸러낸다.

```logql
{namespace="traefik"} |~ `(?i)(level=error|"level":"error"| ERR )`
sum by (namespace) (count_over_time({namespace=~"$namespace"} |~ `(?i)(error|exception)` [$__interval]))
```

| 문법 | 의미 |
| --- | --- |
| `{namespace="…", pod=~"…"}` | stream selector. Alloy가 붙인 `namespace`, `pod`, `container`, `app`, `node` label만 쓸 수 있다 |
| `\|= "text"`, `!= "text"` | 문자열 포함, 제외 |
| `\|~ "re"`, `!~ "re"` | 정규식 포함, 제외. `(?i)`는 대소문자 무시 |
| `count_over_time({…}[5m])` | 구간 안 로그 줄 수. PromQL처럼 `sum by`로 묶을 수 있다 |
| `\| json`, `\| logfmt` | 본문을 파싱해 필드를 label처럼 쓴다 |

로그 level label이 없어 오류 로그는 본문 정규식으로 찾는다. 백틱(`` ` ``)으로 감싸면 역슬래시를 이스케이프하지
않아도 된다.

## 자주 하는 실수

| 증상 | 원인 | 해결 |
| --- | --- | --- |
| 값이 비정상적으로 크다 | Counter를 `rate` 없이 그림 | `rate`/`increase`를 씌운다 |
| 값이 두 배로 나온다 | cAdvisor의 Pod 합계 시계열까지 합산 | `container!="", image!=""` |
| `No data`인데 정상인지 모르겠다 | 비교·필터 결과가 비어 있음 | `or vector(0)`, 또는 `up`으로 수집 여부 확인 |
| `many-to-many matching not allowed` | 오른쪽에 같은 label 조합이 여러 개 | 오른쪽을 `max by (…)`로 줄인다 |
| `histogram_quantile`이 `NaN` | 요청이 없거나 `le`를 집계에서 뺌 | `by (le, …)` 확인, 요청 유무 확인 |
| 그래프가 계단처럼 끊긴다 | `rate` 구간이 scrape 주기보다 짧음 | `$__rate_interval` 사용 |
| `namespace`가 `cert-manager`로 나온다 | target label이 exporter label을 덮음 | ServiceMonitor `honorLabels: true` |

## 참고 문서

- [Querying basics](https://prometheus.io/docs/prometheus/latest/querying/basics/)
- [Operators](https://prometheus.io/docs/prometheus/latest/querying/operators/)
- [Functions](https://prometheus.io/docs/prometheus/latest/querying/functions/)
- [Histograms and summaries](https://prometheus.io/docs/practices/histograms/)
- [Grafana Prometheus template variables](https://grafana.com/docs/grafana/latest/datasources/prometheus/template-variables/)
- [Grafana variables](https://grafana.com/docs/grafana/latest/dashboards/variables/add-template-variables/)
- [LogQL](https://grafana.com/docs/loki/latest/query/)
