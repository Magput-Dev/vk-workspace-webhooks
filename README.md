# VK Workspace alert webhooks

Небольшой Python-сервис принимает уведомления мониторинга и пересылает их в VK Workspace через `mailru-im-bot`. Для каждого источника задан отдельный endpoint, секрет и ID канала.

| Источник | Endpoint | Переменные назначения и секрета |
| --- | --- | --- |
| Alertmanager | `POST /webhooks/alertmanager` | `ALERTMANAGER_ALLOWED_CHANNEL_IDS`, `ALERTMANAGER_WEBHOOK_SECRET`; канал выбирается заголовком `X-VK-Workspace-Channel-ID` |
| NXS Backup | `POST /webhooks/nxs-backup` | `NXS_BACKUP_CHANNEL_ID`, `NXS_BACKUP_WEBHOOK_SECRET` |
| Zabbix | `POST /webhooks/zabbix` | `ZABBIX_CHANNEL_ID`, `ZABBIX_WEBHOOK_SECRET` |

Каждый запрос должен включать секрет endpoint в `X-Webhook-Token`; для Alertmanager дополнительно поддерживается стандартный `Authorization: Bearer <secret>`. Заголовок `X-VK-Workspace-Channel-ID` задаёт канал Alertmanager, а сервис отправит сообщение только в ID из allowlist `ALERTMANAGER_ALLOWED_CHANNEL_IDS`. Для production используйте случайные разные секреты, TLS и Kubernetes Secret. Не отправляйте реальные секреты в Git, URL или логи.

## Требования

- Python 3.10 для локального запуска (Docker образ использует Python 3.10; SDK `mailru-im-bot==0.0.21` — старая библиотека; версии Python 3.11–3.12 не проверялись).
- Docker для контейнерного образа.
- Kubernetes и Helm 3 для production-развёртывания.

SDK использует `https://myteam.mail.ru/bot/v1` по умолчанию в конфигурации сервиса. При необходимости endpoint можно переопределить через `VK_WORKSPACE_API_URL`. Боту требуется доступ к целевым каналам.

## Локальная разработка

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
cp .env.example .env
# Заполните значения .env; приложение не стартует с пустыми значениями при отправке
uvicorn app.main:app --reload
```

Здоровье процесса: `GET http://localhost:8000/health/live`. Готовность к работе: `GET http://localhost:8000/health/ready` (вернёт 503, пока не заданы bot token, три канала, три секрета и sender). OpenAPI доступен на `/docs`.

Проверка локально без реального VK Workspace API:

```bash
pytest
```

## Конфигурация

Скопируйте `.env.example` и задайте параметры:

| Переменная | Обязательна для readiness | Значение |
| --- | --- | --- |
| `VK_WORKSPACE_BOT_TOKEN` | Да | Токен бота VK Workspace |
| `VK_WORKSPACE_API_URL` | Нет | По умолчанию `https://myteam.mail.ru/bot/v1` |
| `ALERTMANAGER_ALLOWED_CHANNEL_IDS` | Да | Разделённый запятыми allowlist channel ID для Alertmanager; реальный получатель задаётся `X-VK-Workspace-Channel-ID` |
| `NXS_BACKUP_CHANNEL_ID` | Да | ID канала для NXS Backup |
| `ZABBIX_CHANNEL_ID` | Да | ID канала для Zabbix |
| `ALERTMANAGER_WEBHOOK_SECRET` | Да | Секрет заголовка Alertmanager |
| `NXS_BACKUP_WEBHOOK_SECRET` | Да | Секрет заголовка NXS Backup |
| `ZABBIX_WEBHOOK_SECRET` | Да | Секрет заголовка Zabbix |
| `NXS_MESSAGE_KEY` | Нет | JSON ключ текста NXS Backup; по умолчанию `message`, допускается dotted path |
| `ZABBIX_MESSAGE_FIELD` | Нет | JSON поле/путь текста; по умолчанию `message` |
| `ZABBIX_SUBJECT_FIELD` | Нет | JSON поле/путь темы; по умолчанию `subject` |
| `MAX_REQUEST_BYTES` | Нет | Максимальный размер входящего JSON, default 1 MiB |
| `MAX_MESSAGE_CHARS` | Нет | Лимит отправляемого сообщения, default 4000 символов |

Пример вызова:

```bash
curl -X POST http://localhost:8000/webhooks/zabbix \
  -H 'Content-Type: application/json' \
  -H 'X-Webhook-Token: replace-with-a-long-random-secret' \
  -d '{"subject":"Problem: host unavailable","message":"Host srv-01 is unreachable"}'
```

## Форматы и настройка источников

### Alertmanager

Принимается стандартный групповой webhook Alertmanager с массивом `alerts`. Весь массив группы преобразуется в одно сообщение: заголовок содержит alertname, статус и severity, затем выводятся summary, description и список уникальных instances. Instance выбирается по `annotations.instance`, `labels.instance`, `labels.node_name`, затем `labels.job`; при отсутствии всех значений он пропускается. `runbook_url`, timestamps и `generatorURL` в сообщение не включаются. Пустой массив тоже даёт диагностическое сообщение. Alertmanager настраивается на `http://<host>/webhooks/alertmanager` (HTTPS рекомендуется); заголовок `X-Webhook-Token` должен содержать `ALERTMANAGER_WEBHOOK_SECRET`. Пример части конфигурации Alertmanager:

```yaml
receivers:
  - name: vk-workspace-critical-alerts
    webhook_configs:
      - url: https://alert-webhooks.magput.ru/webhooks/alertmanager
        http_config:
          bearer_token_file: /etc/secrets/alertmanager-webhooks/alertmanager_secret
          http_headers:
            X-VK-Workspace-Channel-ID:
              values: ["<ID канала>"]
```

Для Alertmanager 3.x пользовательские заголовки задаются через `http_config.http_headers` (Prometheus common `Headers`), а секрет bearer token считывается из файла. Не помещайте секрет в query string.

### NXS Backup

Сервис ожидает POST JSON. По умолчанию текст читается из ключа `message`; настройте NXS Backup `payload_message_key: message`. Для своей структуры укажите `NXS_MESSAGE_KEY` (поддерживаются dotted path, например `event.text`) и выставьте соответствующий `payload_message_key` у отправителя. Пример конфигурации уведомления NXS Backup:

```yaml
webhooks:
  - enabled: true
    webhook_url: https://alerts.example.com/webhooks/nxs-backup
    payload_message_key: message
    extra_payload:
      source: nxs-backup
    extra_headers:
      X-Webhook-Token: '<значение NXS_BACKUP_WEBHOOK_SECRET>'
    insecure_tls: false
    message_level: warning
```

Дополнительные поля JSON будут приложены к уведомлению как Details. Если ключ сообщения отсутствует или пуст, endpoint ответит 422, чтобы неверно настроенный источник был замечен.

### Zabbix

Универсального payload для всех версий/Media type Zabbix нет: обычно сценарий webhook сам задаёт тело запроса. Сервис по умолчанию ожидает JSON вида:

```json
{"subject":"Problem: {EVENT.NAME}","message":"Host: {HOST.NAME}\nStatus: {EVENT.STATUS}"}
```

Настройте Media type/скрипт Zabbix на POST `/webhooks/zabbix`, передавайте `X-Webhook-Token: <ZABBIX_WEBHOOK_SECRET>` и отправляйте поля `subject` и `message`. Имена и вложенные пути настраиваются переменными `ZABBIX_SUBJECT_FIELD` и `ZABBIX_MESSAGE_FIELD`. Если эти поля не обнаружены, будет отправлен JSON целиком, чтобы не терять пользовательские параметры; предоставьте реальный payload для настройки более точного отображения.

## Поведение доставки и ошибки

- Неверный/отсутствующий токен: HTTP 401; endpoint без настроенного секрета: 503.
- Некорректный JSON или тело не объект: 400; превышен размер запроса: 413.
- Не хватает поля сообщения NXS Backup: 422.
- Нет destination channel: 503; ошибка отправки в VK Workspace: 502, чтобы источник мог повторить webhook.
- HTTP 200 возвращается после отправки всех сообщений. Повторы от источника не дедуплицируются и могут создать повторные сообщения. Если часть группы Alertmanager уже отправлена до сетевого сбоя, повтор webhook может отправить её повторно.
- Длинные сообщения обрезаются с отметкой `(truncated)`. Тела запросов и значения секретов не логируются.

## Docker и Helm

Собрать образ:

```bash
docker build -t vk-workspace-alert-webhooks:0.2.0 .
```

Для Helm сначала создайте Secret с credentials приложения (ключи должны совпадать с `.env.example`), затем установите chart. `ALERTMANAGER_ALLOWED_CHANNEL_IDS` — несекретный allowlist; передайте его через `extraEnv` values, не через `--set`:

```bash
kubectl create namespace monitoring
kubectl -n monitoring create secret generic alert-webhooks-env \
  --from-literal=VK_WORKSPACE_BOT_TOKEN='...' \
  --from-literal=NXS_BACKUP_CHANNEL_ID='...' \
  --from-literal=ZABBIX_CHANNEL_ID='...' \
  --from-literal=ALERTMANAGER_WEBHOOK_SECRET='...' \
  --from-literal=NXS_BACKUP_WEBHOOK_SECRET='...' \
  --from-literal=ZABBIX_WEBHOOK_SECRET='...'
cat > webhook-values.yaml <<'EOF'
extraEnv:
  - name: ALERTMANAGER_ALLOWED_CHANNEL_IDS
    value: critical-channel-id,info-channel-id,dev-channel-id
EOF
helm upgrade --install alert-webhooks ./helm/alert-webhooks \
  --namespace monitoring \
  --set image.repository=ghcr.io/magput-dev/vk-workspace-webhooks \
  --set image.tag=0.2.0 \
  --set existingSecret=alert-webhooks-env \
  -f webhook-values.yaml
```

Не передавайте credentials через `--set` или публичные Helm values. `HTTPRoute` выключен по умолчанию. Чтобы включить его, настройте Gateway API controller и укажите ссылку на Gateway:

```bash
helm upgrade --install alert-webhooks ./helm/alert-webhooks \
  --namespace monitoring \
  --set httpRoute.enabled=true \
  --set httpRoute.parentRefs[0].name=public-gateway
```

Chart оставляет `HTTPRoute` выключенным по умолчанию. Для внешнего маршрута задайте Gateway API parentRef и hostname в values, например `parentRefs: [{name: external-eg, namespace: envoy-gateway-system}]` и `hostnames: [alert-webhooks.magput.ru]`. TLS выдаётся listener Gateway; DNS hostname должен указывать на внешний Gateway.

Для проксирования webhook используйте `Authorization: Bearer <ALERTMANAGER_WEBHOOK_SECRET>` и заголовок `X-VK-Workspace-Channel-ID`. В Alertmanager 3.x для пользовательских заголовков используется `http_config.http_headers` (формат Prometheus common `Headers`); для токена — `bearer_token_file`. Пример receiver:

```yaml
webhook_configs:
  - url: https://alert-webhooks.magput.ru/webhooks/alertmanager
    send_resolved: true
    http_config:
      bearer_token_file: /etc/secrets/alertmanager-webhooks/alertmanager_secret
      http_headers:
        X-VK-Workspace-Channel-ID:
          values: ["<VK_CHANNEL_ID>"]
```

Полная маршрутизация по `team`/`severity` описана в monitoring helmfile.

Вместо заранее созданного Kubernetes Secret можно включить HashiCorp Vault Secrets Operator (VSO). В кластере заранее должны быть установлены VSO и подходящий `VaultAuth`; Vault-секрет должен содержать ключи из `.env.example`. Укажите ID каналов через `extraEnv` в values-файле, а секретные переменные оставьте в Secret:

```yaml
vaultSecret:
  enabled: true
  vaultAuthRef: app-vault-auth
  mount: kv
  path: monitoring/alert-webhooks
  type: kv-v2
  destination:
    name: alert-webhooks-env # необязательно; по умолчанию используется fullname релиза
extraEnv:
  - name: ALERTMANAGER_ALLOWED_CHANNEL_IDS
    value: critical-channel-id,info-channel-id,dev-channel-id
```

При включённом VSO chart создаёт `VaultStaticSecret`, а Deployment использует создаваемый им Secret через `envFrom`. `existingSecret` применяется, если `vaultSecret.enabled=false`. Не храните значения секретов в Helm values.

Сборка/публикация контейнера и публикация Helm chart — независимые GitHub Actions workflows с отдельными триггерами и версиями:

- `.github/workflows/build-image.yml`: push в `main` публикует `main`, `latest` и `sha-<commit>`; тег `image-vX.Y.Z` публикует соответствующую версию образа. `workflow_dispatch` позволяет передать `image_version`.
- `.github/workflows/publish-helm-chart.yml`: push в `main` публикует CI-версию чарта; тег `chart-vX.Y.Z` публикует чарт этой версии. `workflow_dispatch` позволяет отдельно задать `chart_version` и `app_version`.

Образ приложения публикуется в `ghcr.io/magput-dev/vk-workspace-webhooks`, Helm chart — в `oci://ghcr.io/magput-dev/charts/alert-webhooks`. `app_version` чарта — отдельная метка версии приложения/образа и не обязана совпадать с `chart_version`. Для изменения поведения приложения обновляйте и тег образа, и `app_version`/коды; один лишь новый Helm chart не меняет запущенный бинарник. Пример установки с различающимися версиями (для релиза формата групповых сообщений используйте образ и chart `0.2.1`):

```bash
helm upgrade --install alert-webhooks \
  oci://ghcr.io/magput-dev/charts/alert-webhooks \
  --version 0.2.1 \
  --namespace monitoring \
  --set image.repository=ghcr.io/magput-dev/vk-workspace-webhooks \
  --set image.tag=0.2.1 \
  --set existingSecret=alert-webhooks-env
```

Chart ожидает наличие Secret; readiness probe остаётся неготовым до полной настройки всех трёх источников.
