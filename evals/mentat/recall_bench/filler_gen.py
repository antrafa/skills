#!/usr/bin/env python3
"""Deterministic filler entries for the large-vault round (seeded; same output every run).

Templates share topics and vocabulary with the 40 original entries (CORS, certificates,
deploys, retries, queues, caches...) but never state the facts the 30 questions ask for.
`check_fillers` verifies that mechanically against questions.json.
"""
from __future__ import annotations

import json
import random
import re
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 20261127
PROJECTS = ["harbor-billing", "quill-cms", "nimbus-gateway", "orbit-crm", "tidal-search", "forge-ci",
            "ember-chat", "vector-ml", "paperlane-hr", "ledgerly-fin", "kite-logistics", "mosaic-design"]
SVC = ["gateway", "auth-api", "search-api", "billing-worker", "media-service", "notifier", "reports-api",
       "importer", "scheduler", "sync-agent"]
VENDOR = ["o provedor de SMS", "o gateway de NF-e", "a API do ERP", "o CDN", "o provedor de e-mail", "o banco parceiro"]
VENDOR_EN = ["the SMS provider", "the tax-invoice gateway", "the ERP API", "the CDN", "the email provider", "the partner bank"]

# (type, lang, tags, title, summary, body). Slots: {p} project, {s} service, {n} {m} {k} numbers, {v} vendor.
EN = [
 ("bug", "CORS preflight failed on {s} after the proxy change", "The browser blocked {s} calls because the proxy dropped the OPTIONS preflight",
  "infra/cors", ["## Symptoms", "- Browser console showed a blocked cross-origin call to {s}; curl worked fine", "", "## Root Cause", "- The reverse proxy answered OPTIONS with 405 before the app could add its headers", "", "## Fix", "- Let the proxy forward OPTIONS to the app and keep a single list of allowed origins in {p} config"]),
 ("bug", "CORS header added two ways on {s}", "Two layers both added the allow-origin header and browsers rejected the response",
  "infra/cors", ["## Symptoms", "- Browsers refused responses from {s} with a multiple-values error", "", "## Root Cause", "- Both the app and the ingress appended the header", "", "## Fix", "- Keep the header in the app only; strip it at the ingress for {p}"]),
 ("bug", "TLS certificate for {s} expired on a holiday", "The {s} certificate expired because auto-renewal had been pointed at a retired account",
  "infra/tls", ["## Symptoms", "- Clients of {s} got handshake errors starting at {m}:00 UTC", "", "## Root Cause", "- The renewal job used credentials of a deleted DNS zone and failed silently", "", "## Fix", "- Renewal job now fails loudly and pages the owner; certificate reissued by hand"]),
 ("decision", "Use short-lived certificates for internal {s}", "Internal services in {p} use certificates that rotate every {k} days",
  "infra/tls", ["## Decision", "- Internal mTLS certificates for {s} are issued for {k} days and rotated by the platform", "", "## Rationale", "- A leaked key is only useful for a short window and rotation is exercised constantly"]),
 ("bug", "Deploy of {s} left half the pods on the old image", "Rolling deploy stalled and {p} served two versions for {m} minutes",
  "process/release", ["## Symptoms", "- Users alternated between old and new behaviour on {s}", "", "## Root Cause", "- A readiness probe pointed at a path that returned 200 before the cache was warm, so the rollout moved on too early", "", "## Fix", "- Probe now checks a dependency-aware health route"]),
 ("decision", "Roll back {p} deploys with the previous tag, not a hotfix", "In {p} a failed deploy is reverted to the last good tag first and fixed afterwards",
  "process/release", ["## Decision", "- On a failed release redeploy the previous tag within {m} minutes; the fix goes through the normal pipeline", "", "## Rationale", "- Time to recover matters more than who finds the bug"]),
 ("learning", "Deploys on Friday afternoons cost us a weekend", "Postmortem note: {p} releases on Friday after {m}:00 were reverted two times",
  "process/release", ["## Learning", "- Both reverts happened outside business hours with no one who knew {s}", "", "## Application", "- {p} releases only when the owner of the change is online for the next hour"]),
 ("bug", "Retry storm took down {s}", "Clients of {s} retried immediately and multiplied the load of an outage",
  "domain/retries", ["## Symptoms", "- A brief database failover became a {m}-minute outage of {s}", "", "## Root Cause", "- Every client retried without delay, so the recovering service was hit by the whole backlog at once", "", "## Fix", "- Retries are capped at {n} attempts and clients stop after the first non-retryable error"]),
 ("decision", "Retry idempotent {s} calls only", "{p} retries reads and calls marked idempotent; writes are never retried blindly",
  "domain/retries", ["## Decision", "- The HTTP client of {p} retries GET and PUT with a stable request id, never plain POST", "", "## Rationale", "- Blind retries of writes are how repeated charges are born"]),
 ("learning", "Retries need a budget", "A global retry budget keeps well-meaning clients from amplifying an incident in {p}",
  "domain/retries", ["## Learning", "- Per-call retry limits add up across layers: three layers with {n} attempts each is a large multiplier", "", "## Application", "- One layer owns retries for {s}; the others fail fast"]),
 ("bug", "Queue consumer of {s} stopped acking", "Messages piled up because the consumer of {s} hung on one slow downstream call",
  "infra/queue", ["## Symptoms", "- Queue depth for {s} grew for {m} minutes while CPU stayed idle", "", "## Root Cause", "- The consumer had no timeout on the call to {v} and every worker blocked", "", "## Fix", "- Added a {k} second timeout and a visibility timeout longer than the worst case"]),
 ("decision", "Queue messages for {p} carry a schema version", "Every message on {p} queues has a version field so consumers can reject what they do not understand",
  "infra/queue", ["## Decision", "- Producers add `schema_version`; consumers skip and park unknown versions", "", "## Rationale", "- Deploys of producers and consumers are never atomic"]),
 ("learning", "Queue depth alone is a bad alert for {s}", "Alert on age of the oldest message rather than on the count in {p}",
  "infra/queue", ["## Learning", "- A queue of {n}k messages can be healthy at peak; one message stuck for an hour is not", "", "## Application", "- Alert on oldest-message age above {m} minutes"]),
 ("bug", "Cache of {s} returned another tenant's data", "A cache key without the tenant id leaked responses between tenants in {p}",
  "infra/cache", ["## Symptoms", "- One customer saw a list that belonged to another", "", "## Root Cause", "- The cache key was built from the path only", "", "## Fix", "- Tenant id is part of every cache key and a test asserts it"]),
 ("decision", "Cache TTL for {s} is {k} minutes", "{s} responses are cached for {k} minutes with explicit invalidation on write",
  "infra/cache", ["## Decision", "- Default TTL of {k} minutes, shorter for anything that shows money", "", "## Rationale", "- Staleness was measured with the product owner and accepted"]),
 ("learning", "Warm the cache before shifting traffic", "A cold cache made the first minutes of a {p} release look like an outage",
  "infra/cache", ["## Learning", "- Latency tripled for {m} minutes after the switch while the cache filled", "", "## Application", "- Prime the {n} most requested keys before the load balancer moves traffic"]),
 ("bug", "Connection pool of {s} exhausted under a slow query", "Pool of {n} connections ran dry because one report held them",
  "infra/postgres", ["## Symptoms", "- {s} returned timeouts to unrelated endpoints", "", "## Root Cause", "- A long report query held connections while others waited", "", "## Fix", "- Reports use a separate pool and a statement timeout of {k} seconds"]),
 ("snippet", "Find the biggest tables in Postgres for {p}", "SQL that lists table sizes to find what to archive",
  "infra/postgres", ["## Snippet", "```sql", "SELECT relname, pg_size_pretty(pg_total_relation_size(relid))", "FROM pg_catalog.pg_statio_user_tables", "ORDER BY pg_total_relation_size(relid) DESC LIMIT 10;", "```", "", "## When", "- Before a storage alert turns into an outage"]),
 ("snippet", "Check replication lag on the {p} replica", "SQL to read replica lag in seconds",
  "infra/postgres", ["## Snippet", "```sql", "SELECT now() - pg_last_xact_replay_timestamp() AS lag;", "```", "", "## When", "- Reports on the replica look stale"]),
 ("bug", "Migration locked the orders table in {p}", "An ALTER TABLE with a default rewrote the table and blocked writes for {m} minutes",
  "infra/postgres", ["## Symptoms", "- Writes to the main table hung during the deploy", "", "## Root Cause", "- The migration added a column with a volatile default in one step", "", "## Fix", "- Add the column nullable, backfill in batches, then set the default"]),
 ("decision", "Index creation in {p} is always concurrent", "Indexes on live tables are created concurrently and outside peak hours",
  "infra/postgres", ["## Decision", "- Use concurrent index builds and check for invalid indexes afterwards", "", "## Rationale", "- A plain build blocks writes for the length of the build"]),
 ("bug", "Login loop after the identity provider changed its cookie", "{p} users bounced between login and the app because of a cookie attribute",
  "domain/auth", ["## Symptoms", "- Users were redirected to the login page again and again", "", "## Root Cause", "- The session cookie lost its attributes behind the new proxy and the browser dropped it", "", "## Fix", "- Cookie is set with explicit attributes at the app, not inferred from the request scheme"]),
 ("decision", "Access tokens in {p} live {k} minutes", "Short access tokens with refresh keep revocation delay small in {p}",
  "domain/auth", ["## Decision", "- Access token lifetime of {k} minutes, refresh token rotated on every use", "", "## Rationale", "- Revocation takes effect within one token lifetime"]),
 ("learning", "Refresh token races on mobile", "Two parallel requests refreshed the same token in {p} and logged the user out",
  "domain/auth", ["## Learning", "- The second refresh used a token that the first had already rotated", "", "## Application", "- Serialize refresh behind a single in-flight promise per client"]),
 ("decision", "Structured logs carry the request id in {p}", "Every log line in {p} includes the request id so traces can be joined",
  "infra/logging", ["## Decision", "- Middleware generates or forwards `x-request-id` and the logger adds it to each line", "", "## Rationale", "- Support questions start from one failing request"]),
 ("bug", "Log volume of {s} blew the logging budget", "A debug statement in a hot loop produced {n} GB a day",
  "infra/logging", ["## Symptoms", "- The logging bill for {p} doubled in a week", "", "## Root Cause", "- A debug log inside a per-item loop was left at info level", "", "## Fix", "- Sampled the log and added a daily volume alert per service"]),
 ("learning", "Do not log request bodies", "Bodies leak personal data into logs; log ids and sizes instead in {p}",
  "domain/privacy", ["## Learning", "- A support export of logs contained customer addresses", "", "## Application", "- Log ids, status and size; redact fields by allow-list"]),
 ("decision", "Feature flags in {p} expire after {k} days", "Every flag has an owner and a removal date in {p}",
  "process/flags", ["## Decision", "- A flag older than {k} days opens a ticket for its owner to remove it", "", "## Rationale", "- Stale flags multiply states nobody tests"]),
 ("bug", "Flag default was true in {s} when the flag service was down", "A failing flag lookup turned an unfinished feature on for everyone",
  "process/flags", ["## Symptoms", "- A half-built screen appeared in production for {m} minutes", "", "## Root Cause", "- The fallback value of the flag client was true", "", "## Fix", "- Fallback is always off; critical kill switches are the exception and documented"]),
 ("bug", "Flaky test in {s} depended on the clock", "A test compared timestamps across midnight UTC and failed once a day",
  "process/testing", ["## Symptoms", "- The pipeline of {p} failed around the same hour each night", "", "## Root Cause", "- The test used the real clock and a fixed date window", "", "## Fix", "- Inject a fake clock; no test reads the system time"]),
 ("learning", "Quarantine flaky tests, but with a deadline", "Quarantined tests in {p} need an owner and {k} days to be fixed or deleted",
  "process/testing", ["## Learning", "- A permanent quarantine list becomes a graveyard", "", "## Application", "- The list is printed on every pipeline run with owners and dates"]),
 ("decision", "Docker images of {p} are built once and promoted", "The same image digest moves from staging to production in {p}",
  "process/release", ["## Decision", "- Build on merge, tag with the commit, promote without rebuilding", "", "## Rationale", "- What was tested is what runs"]),
 ("bug", "Image of {s} grew to {n}00 MB", "A build stage copied the whole repository and the package cache into the final image",
  "tool/docker", ["## Symptoms", "- Pulls of {s} took minutes on new nodes", "", "## Root Cause", "- Missing ignore file and a single-stage Dockerfile", "", "## Fix", "- Multi-stage build; ignore file excludes tests, docs and local caches"]),
 ("snippet", "Show the largest layers of an image", "Shell to find what makes a container image big",
  "tool/docker", ["## Snippet", "```sh", "docker history --no-trunc --format '{{.Size}}\\t{{.CreatedBy}}' IMAGE | sort -hr | head", "```", "", "## When", "- An image grows without an obvious reason"]),
 ("bug", "DNS change of {s} did not reach some clients", "Clients cached the old address longer than the record TTL in {p}",
  "infra/dns", ["## Symptoms", "- After the cutover a fraction of traffic still hit the old host for hours", "", "## Root Cause", "- A resolver inside the JVM cached lookups forever", "", "## Fix", "- Set the JVM DNS cache to {k} seconds and lowered the record TTL a day before the move"]),
 ("learning", "Lower the TTL before a cutover, not during", "A DNS TTL change only helps once the old TTL has expired in {p}",
  "infra/dns", ["## Learning", "- Lowering the TTL at cutover time changes nothing for already cached answers", "", "## Application", "- Lower it at least one old-TTL ahead of the move"]),
 ("bug", "Pagination skipped rows in {s}", "Offset pagination returned repeated rows and gaps while rows were inserted in {p}",
  "domain/api", ["## Symptoms", "- A client importing from {s} missed records", "", "## Root Cause", "- Offset pages shift when new rows arrive at the top", "", "## Fix", "- Keyset pagination on (created_at, id)"]),
 ("decision", "Timeouts are set on every outbound call", "No outbound call in {p} runs without an explicit timeout",
  "domain/api", ["## Decision", "- Connect timeout 2 seconds, total timeout per call documented next to the client", "", "## Rationale", "- Default infinite timeouts turn a slow dependency into an outage of {s}"]),
 ("learning", "Circuit breakers need a half-open probe", "A breaker that never tests recovery keeps {s} degraded long after {v} is back",
  "domain/api", ["## Learning", "- The breaker of {s} stayed open for {m} minutes after the dependency healed", "", "## Application", "- Allow one probe request per interval while open"]),
 ("decision", "Webhooks from {p} are signed and retried by us", "{p} delivers webhooks with a signature header and a retry schedule",
  "infra/webhooks", ["## Decision", "- Deliveries carry an HMAC header and a delivery id; failures are retried for {k} hours", "", "## Rationale", "- Receivers can verify the sender and discard repeats on their side"]),
 ("bug", "Uploads of {s} failed above {n} MB", "Large uploads died at the proxy body limit in {p}",
  "domain/uploads", ["## Symptoms", "- Uploads above the limit returned an unhelpful gateway error", "", "## Root Cause", "- The proxy limit was lower than the app limit", "", "## Fix", "- Aligned both limits and return a clear message to the client"]),
 ("decision", "Backups of {p} are restored every month", "A backup is not a backup until a restore has been rehearsed in {p}",
  "infra/backup", ["## Decision", "- Restore last night's backup into a scratch database every month and run smoke queries", "", "## Rationale", "- Two earlier backups turned out to be unusable"]),
 ("learning", "Memory limit below the JVM heap kills pods", "Container limit and JVM heap must be sized together in {p}",
  "infra/kubernetes", ["## Learning", "- {s} was OOM-killed although heap usage looked fine; off-heap memory was ignored", "", "## Application", "- Limit = heap + {n}00 MB headroom; set heap as a percentage of the limit"]),
 ("bug", "CPU throttling made {s} slow without high CPU", "Low CPU limits throttled {s} even at modest usage",
  "infra/kubernetes", ["## Symptoms", "- Latency spikes of {s} with CPU graphs below 50 percent", "", "## Root Cause", "- The limit was too close to the request and the scheduler throttled bursts", "", "## Fix", "- Raised the limit and watch the throttled-periods metric"]),
 ("decision", "Releases of {p} follow a monthly train", "{p} ships to production on a fixed monthly train with hotfixes outside it",
  "process/release", ["## Decision", "- Release cut on the first Tuesday; anything late waits for the next train", "", "## Rationale", "- Predictability for support and for the customers' change windows"]),
 ("learning", "Small pull requests get reviewed faster", "Pull requests under {n}00 lines get answers the same day in {p}",
  "process/git", ["## Learning", "- Large changes wait days and attract shallow review", "", "## Application", "- Split by behaviour, not by file; refactors go in their own pull request"]),
 ("decision", "Long-lived branches in {p} are discouraged", "Prefer trunk-based work with flags over branches that live for weeks",
  "process/git", ["## Decision", "- Branches are merged or rebased within the sprint; unfinished work hides behind a flag", "", "## Rationale", "- Merge pain grows faster than the branch ages"]),
 ("episodic", "Incident review: {s} slowdown", "Timeline of a slowdown of {s} and what we changed in {p}",
  "process/incident", ["## Timeline", "- {m}:05 alert on latency; {m}:20 cause found in a new query; {m}:40 query rolled back", "", "## Follow-ups", "- Query review checklist; slow query log reviewed weekly"]),
 ("learning", "Idempotency keys must outlive the retry window", "Keys that expire before the client stops retrying let repeated requests through in {p}",
  "domain/payments", ["## Learning", "- {s} kept keys for {k} minutes while clients retried for hours", "", "## Application", "- Key retention is longer than the longest client retry schedule"]),
 ("bug", "Currency rounding differed between {s} and the report", "Totals were off by one unit because two places rounded differently in {p}",
  "domain/payments", ["## Symptoms", "- Finance saw a one-unit difference on some invoices", "", "## Root Cause", "- One path rounded half up, the other half to even", "", "## Fix", "- A single rounding helper and a test on the boundary values"]),
 ("decision", "Scheduled jobs of {p} use a distributed lock", "Cron-style jobs take a lock so only one instance runs per schedule",
  "infra/scheduling", ["## Decision", "- Jobs acquire a lease in the database before running and renew it while working", "", "## Rationale", "- Scaling the deployment must not multiply the job"]),
 ("bug", "Job of {s} ran the daylight-saving hour two times", "A schedule in local time fired two times on the clock change in {p}",
  "area/time", ["## Symptoms", "- A nightly export ran two times on one night of the year", "", "## Root Cause", "- The schedule was expressed in a local zone", "", "## Fix", "- Schedules and stored timestamps in UTC; conversion only at the edge"]),
 ("bug", "Push notifications arrived in pairs on {p}", "A client registered two listeners and showed each notification two times",
  "area/notifications", ["## Symptoms", "- Some users got every notification in pairs", "", "## Root Cause", "- The listener was registered on each screen mount", "", "## Fix", "- Register once at app start and remove on teardown"]),
 ("bug", "Build of the {p} app broke on a clean machine", "A lockfile and a global tool version differed between laptops and CI",
  "tool/npm", ["## Symptoms", "- Works on my machine, fails in CI", "", "## Root Cause", "- A globally installed tool shadowed the pinned one", "", "## Fix", "- Run tools through the package scripts and pin versions in the lockfile"]),
 ("learning", "Search relevance needs a judged query set", "Tuning {s} without a fixed list of queries and expected results only moves problems around",
  "domain/search", ["## Learning", "- A boost that helped one query hurt {n} others", "", "## Application", "- Keep {k} judged queries and compare before and after every change"]),
 ("decision", "Reports in {p} are generated asynchronously", "Large exports run as background jobs and the user gets a download link",
  "domain/reports", ["## Decision", "- Anything expected to take more than {k} seconds is queued and notified", "", "## Rationale", "- Browser and proxy timeouts make long requests unreliable"]),
]

PT = [
 ("bug", "Preflight de CORS falhou no {s} depois da troca do proxy", "O navegador bloqueou chamadas ao {s} porque o proxy derrubou o OPTIONS",
  "infra/cors", ["## Sintomas", "- O console mostrava chamada bloqueada para o {s}; no curl funcionava", "", "## Causa raiz", "- O proxy respondia OPTIONS com 405 antes de a aplicação colocar os cabeçalhos", "", "## Correção", "- O proxy repassa o OPTIONS e a lista de origens permitidas fica só na configuração do {p}"]),
 ("decision", "Origens permitidas do {p} ficam em uma lista única", "CORS do {p} lê uma lista de origens versionada, sem curinga em produção",
  "infra/cors", ["## Decisão", "- Origens vêm de arquivo de configuração por ambiente; curinga só em desenvolvimento", "", "## Justificativa", "- Curinga com credenciais abre a API para qualquer site"]),
 ("bug", "Certificado do {s} venceu no feriado", "O certificado do {s} expirou porque a renovação apontava para uma conta antiga",
  "infra/tls", ["## Sintomas", "- Clientes do {s} recebiam erro de handshake a partir das {m}h", "", "## Causa raiz", "- O job de renovação usava credenciais de uma zona DNS apagada e falhava sem avisar", "", "## Correção", "- Job agora falha alto e avisa o responsável; certificado reemitido na mão"]),
 ("decision", "Certificados internos do {p} rodam a cada {k} dias", "Os serviços internos do {p} usam certificados curtos renovados pela plataforma",
  "infra/tls", ["## Decisão", "- mTLS interno com certificado de {k} dias, renovação automática", "", "## Justificativa", "- Chave vazada serve por pouco tempo e a renovação é exercitada sempre"]),
 ("learning", "Certificado novo exige reiniciar o cliente Java", "O cliente do {s} guardava o certificado antigo em memória até reiniciar",
  "infra/tls", ["## Aprendizado", "- Depois da troca, o {s} continuou usando a cadeia antiga por {m} horas", "", "## Aplicação", "- A troca de certificado inclui reinício controlado dos consumidores"]),
 ("bug", "Deploy do {s} deixou metade dos pods na imagem velha", "O rollout travou e o {p} serviu duas versões por {m} minutos",
  "process/release", ["## Sintomas", "- Usuários viam ora o comportamento novo, ora o antigo", "", "## Causa raiz", "- A sonda de prontidão respondia 200 antes de o cache aquecer, e o rollout avançava cedo demais", "", "## Correção", "- A sonda agora consulta uma rota que testa as dependências"]),
 ("decision", "Rollback do {p} é feito com a tag anterior", "Em deploy ruim do {p}, volta-se a tag anterior e só depois se corrige",
  "process/release", ["## Decisão", "- Redeploy da tag anterior em até {m} minutos; a correção segue o pipeline normal", "", "## Justificativa", "- Tempo de recuperação pesa mais que achar o culpado"]),
 ("learning", "Deploy na sexta à tarde custou um fim de semana", "Nota de pós-mortem: duas versões do {p} lançadas depois das {m}h foram revertidas",
  "process/release", ["## Aprendizado", "- Os dois rollbacks aconteceram sem ninguém que conhecesse o {s} online", "", "## Aplicação", "- Só se publica com o autor da mudança disponível na hora seguinte"]),
 ("bug", "Tempestade de retentativas derrubou o {s}", "Clientes do {s} repetiam na hora e multiplicaram a carga de uma queda",
  "domain/retries", ["## Sintomas", "- Uma troca rápida de primário do banco virou {m} minutos de indisponibilidade", "", "## Causa raiz", "- Todos os clientes repetiam sem espera, e o serviço recuperando recebia o acúmulo inteiro", "", "## Correção", "- Máximo de {n} tentativas e parada imediata em erro que não adianta repetir"]),
 ("decision", "Só repetimos chamadas idempotentes no {p}", "O {p} repete leituras e chamadas idempotentes; escrita nunca é repetida às cegas",
  "domain/retries", ["## Decisão", "- O cliente HTTP repete GET e PUT com id de requisição estável, nunca POST puro", "", "## Justificativa", "- Repetição cega de escrita é como nascem os duplicados"]),
 ("learning", "Retentativa precisa de orçamento", "Um limite global evita que clientes bem-intencionados ampliem um incidente no {p}",
  "domain/retries", ["## Aprendizado", "- Limites por chamada se somam entre camadas: três camadas com {n} tentativas é um multiplicador grande", "", "## Aplicação", "- Uma camada só cuida das tentativas do {s}; as outras falham rápido"]),
 ("bug", "Consumidor da fila do {s} parou de confirmar", "Mensagens acumularam porque o consumidor travou numa chamada lenta",
  "infra/queue", ["## Sintomas", "- A fila do {s} cresceu por {m} minutos com a CPU ociosa", "", "## Causa raiz", "- O consumidor não tinha timeout na chamada para {v} e todos os workers bloquearam", "", "## Correção", "- Timeout de {k} segundos e visibilidade da mensagem maior que o pior caso"]),
 ("decision", "Mensagens das filas do {p} levam versão de schema", "Toda mensagem do {p} tem um campo de versão para o consumidor rejeitar o que não entende",
  "infra/queue", ["## Decisão", "- Produtores enviam `schema_version`; consumidores separam versões desconhecidas", "", "## Justificativa", "- Deploy de produtor e consumidor nunca é atômico"]),
 ("learning", "Tamanho da fila é um alerta ruim", "Alertar pela idade da mensagem mais antiga, não pela contagem, no {p}",
  "infra/queue", ["## Aprendizado", "- Uma fila de {n}k mensagens pode estar saudável no pico; uma mensagem parada há uma hora não", "", "## Aplicação", "- Alerta quando a mais antiga passa de {m} minutos"]),
 ("bug", "Cache do {s} devolveu dado de outro cliente", "Chave de cache sem o id do cliente vazou respostas entre clientes no {p}",
  "infra/cache", ["## Sintomas", "- Um cliente viu uma lista que era de outro", "", "## Causa raiz", "- A chave do cache era montada só com o caminho", "", "## Correção", "- O id do cliente entra em toda chave e há um teste que garante"]),
 ("decision", "TTL do cache do {s} é de {k} minutos", "Respostas do {s} ficam {k} minutos em cache, com invalidação ao gravar",
  "infra/cache", ["## Decisão", "- TTL padrão de {k} minutos, menor para tudo que mostra dinheiro", "", "## Justificativa", "- A defasagem foi combinada com o dono do produto"]),
 ("learning", "Aquecer o cache antes de virar o tráfego", "Cache frio fez os primeiros minutos de uma versão do {p} parecerem queda",
  "infra/cache", ["## Aprendizado", "- A latência triplicou por {m} minutos enquanto o cache enchia", "", "## Aplicação", "- Pré-carregar as {n} chaves mais pedidas antes de mover o tráfego"]),
 ("bug", "Pool de conexões do {s} esgotou com consulta lenta", "O pool de {n} conexões secou porque um relatório as segurou",
  "infra/postgres", ["## Sintomas", "- O {s} devolvia timeout em endpoints sem relação", "", "## Causa raiz", "- Uma consulta longa de relatório ocupava conexões enquanto as demais esperavam", "", "## Correção", "- Relatórios usam pool separado e statement timeout de {k} segundos"]),
 ("snippet", "Listar as maiores tabelas do banco do {p}", "SQL para ver o tamanho das tabelas e decidir o que arquivar",
  "infra/postgres", ["## Snippet", "```sql", "SELECT relname, pg_size_pretty(pg_total_relation_size(relid))", "FROM pg_catalog.pg_statio_user_tables", "ORDER BY pg_total_relation_size(relid) DESC LIMIT 10;", "```", "", "## Quando", "- Antes de o alerta de espaço virar incidente"]),
 ("snippet", "Ver as consultas mais lentas em andamento", "SQL para listar consultas rodando há mais de um minuto",
  "infra/postgres", ["## Snippet", "```sql", "SELECT pid, now() - query_start AS duracao, left(query, 80)", "FROM pg_stat_activity WHERE state = 'active'", "ORDER BY duracao DESC LIMIT 5;", "```", "", "## Quando", "- A aplicação do {p} está lenta e o banco é o suspeito"]),
 ("bug", "Migração travou a tabela de pedidos do {p}", "Um ALTER TABLE reescreveu a tabela e bloqueou gravações por {m} minutos",
  "infra/postgres", ["## Sintomas", "- Gravações na tabela principal ficaram penduradas durante o deploy", "", "## Causa raiz", "- A migração adicionou coluna com valor padrão volátil em um passo só", "", "## Correção", "- Coluna nula primeiro, preenchimento em lotes, valor padrão por último"]),
 ("decision", "Índices do {p} são criados de forma concorrente", "Índice em tabela viva é criado sem bloquear e fora do pico",
  "infra/postgres", ["## Decisão", "- Criação concorrente e conferência de índices inválidos depois", "", "## Justificativa", "- A criação comum bloqueia gravações pelo tempo todo da construção"]),
 ("bug", "Laço de login depois que o provedor de identidade mudou o cookie", "Usuários do {p} ficavam entre login e aplicação por causa de um atributo do cookie",
  "domain/auth", ["## Sintomas", "- O usuário era mandado de novo para a tela de login sem parar", "", "## Causa raiz", "- O cookie de sessão perdia atributos atrás do novo proxy e o navegador o descartava", "", "## Correção", "- Atributos do cookie definidos de forma explícita na aplicação"]),
 ("decision", "Token de acesso do {p} dura {k} minutos", "Token curto com renovação mantém pequeno o atraso para revogar",
  "domain/auth", ["## Decisão", "- Token de acesso de {k} minutos, refresh rotacionado a cada uso", "", "## Justificativa", "- A revogação vale em no máximo uma vida de token"]),
 ("learning", "Corrida de refresh token no mobile", "Duas requisições paralelas renovaram o mesmo token no {p} e deslogaram o usuário",
  "domain/auth", ["## Aprendizado", "- A segunda renovação usou um token que a primeira já tinha trocado", "", "## Aplicação", "- Serializar a renovação em uma promessa única por cliente"]),
 ("decision", "Logs do {p} levam o id da requisição", "Toda linha de log do {p} traz o id da requisição para juntar rastros",
  "infra/logging", ["## Decisão", "- Middleware gera ou repassa `x-request-id` e o logger o inclui", "", "## Justificativa", "- Chamado de suporte começa por uma requisição que falhou"]),
 ("bug", "Volume de log do {s} estourou o orçamento", "Um log de debug em laço quente gerou {n} GB por dia",
  "infra/logging", ["## Sintomas", "- A conta de logs do {p} dobrou em uma semana", "", "## Causa raiz", "- Um debug dentro de laço por item ficou em nível info", "", "## Correção", "- Amostragem do log e alerta diário de volume por serviço"]),
 ("learning", "Não logar corpo de requisição", "Corpo vaza dado pessoal no log; registrar ids e tamanho no {p}",
  "domain/privacy", ["## Aprendizado", "- Uma exportação de logs para o suporte trazia endereços de clientes", "", "## Aplicação", "- Logar id, status e tamanho; mascarar campos por lista permitida"]),
 ("decision", "Flags do {p} expiram em {k} dias", "Toda flag tem dono e data de remoção no {p}",
  "process/flags", ["## Decisão", "- Flag com mais de {k} dias abre chamado para o dono remover", "", "## Justificativa", "- Flag esquecida multiplica estados que ninguém testa"]),
 ("bug", "Flag ligada por padrão quando o serviço de flags caiu", "Falha na consulta ligou uma funcionalidade inacabada para todo mundo no {s}",
  "process/flags", ["## Sintomas", "- Uma tela pela metade apareceu em produção por {m} minutos", "", "## Causa raiz", "- O valor de contingência do cliente de flags era verdadeiro", "", "## Correção", "- Contingência sempre desligada; interruptores críticos são exceção documentada"]),
 ("bug", "Teste instável do {s} dependia do relógio", "Um teste comparava horários na virada do dia UTC e falhava uma vez por dia",
  "process/testing", ["## Sintomas", "- O pipeline do {p} falhava mais ou menos na mesma hora toda noite", "", "## Causa raiz", "- O teste usava o relógio real e uma janela de datas fixa", "", "## Correção", "- Relógio injetado; nenhum teste lê a hora do sistema"]),
 ("learning", "Testes instáveis vão para quarentena com prazo", "Teste em quarentena no {p} tem dono e {k} dias para ser consertado ou apagado",
  "process/testing", ["## Aprendizado", "- Lista de quarentena sem prazo vira cemitério", "", "## Aplicação", "- A lista aparece em toda execução do pipeline com donos e datas"]),
 ("decision", "Imagem do {p} é construída uma vez e promovida", "O mesmo digest de imagem passa de homologação para produção",
  "process/release", ["## Decisão", "- Build no merge, tag com o commit, promoção sem reconstruir", "", "## Justificativa", "- O que foi testado é o que roda"]),
 ("bug", "Imagem do {s} chegou a {n}00 MB", "Uma etapa do build copiou o repositório inteiro e o cache de pacotes",
  "tool/docker", ["## Sintomas", "- O pull do {s} levava minutos em nós novos", "", "## Causa raiz", "- Faltava arquivo de exclusão e o Dockerfile tinha uma etapa só", "", "## Correção", "- Build em várias etapas; exclusão de testes, docs e caches locais"]),
 ("bug", "Troca de DNS do {s} não chegou a alguns clientes", "Clientes guardaram o endereço antigo por mais tempo que o TTL do registro",
  "infra/dns", ["## Sintomas", "- Depois da virada, parte do tráfego ainda ia para o host antigo por horas", "", "## Causa raiz", "- Um cache de resolução dentro da JVM guardava respostas para sempre", "", "## Correção", "- Cache da JVM em {k} segundos e TTL do registro reduzido um dia antes"]),
 ("learning", "Baixar o TTL antes da virada, não durante", "Mudar o TTL do DNS só ajuda depois que o TTL antigo expirou no {p}",
  "infra/dns", ["## Aprendizado", "- Baixar o TTL na hora da virada não muda respostas já guardadas", "", "## Aplicação", "- Baixar com pelo menos um TTL antigo de antecedência"]),
 ("bug", "Paginação do {s} pulava registros", "Paginação por deslocamento devolvia repetidos e lacunas enquanto entravam linhas novas",
  "domain/api", ["## Sintomas", "- Um cliente que importava do {s} perdia registros", "", "## Causa raiz", "- As páginas deslocam quando linhas novas chegam no topo", "", "## Correção", "- Paginação por chave em (created_at, id)"]),
 ("decision", "Toda chamada externa do {p} tem timeout", "Nenhuma chamada de saída roda sem tempo limite explícito",
  "domain/api", ["## Decisão", "- Timeout de conexão de 2 segundos e total documentado junto do cliente", "", "## Justificativa", "- Timeout infinito transforma uma dependência lenta em queda do {s}"]),
 ("learning", "Disjuntor precisa de sonda semiaberta", "Disjuntor que nunca testa a recuperação mantém o {s} degradado depois que {v} volta",
  "domain/api", ["## Aprendizado", "- O disjuntor do {s} ficou aberto por {m} minutos após a dependência se recuperar", "", "## Aplicação", "- Permitir uma requisição de teste por intervalo enquanto aberto"]),
 ("decision", "Webhooks do {p} são assinados e repetidos por nós", "O {p} entrega webhooks com assinatura e calendário de nova tentativa",
  "infra/webhooks", ["## Decisão", "- Entregas levam cabeçalho HMAC e id de entrega; falhas são repetidas por {k} horas", "", "## Justificativa", "- Quem recebe verifica o remetente e descarta repetidos do seu lado"]),
 ("bug", "Upload do {s} falhava acima de {n} MB", "Uploads grandes morriam no limite de corpo do proxy",
  "domain/uploads", ["## Sintomas", "- Uploads acima do limite devolviam erro de gateway sem explicação", "", "## Causa raiz", "- O limite do proxy era menor que o da aplicação", "", "## Correção", "- Limites alinhados e mensagem clara ao cliente"]),
 ("decision", "Backup do {p} é restaurado todo mês", "Backup só vale depois de um restore ensaiado no {p}",
  "infra/backup", ["## Decisão", "- Restaurar o backup da véspera em banco de teste todo mês e rodar consultas de fumaça", "", "## Justificativa", "- Dois backups antigos se mostraram inutilizáveis"]),
 ("learning", "Limite de memória abaixo do heap derruba o pod", "Limite do contêiner e heap da JVM devem ser dimensionados juntos no {p}",
  "infra/kubernetes", ["## Aprendizado", "- O {s} morria por falta de memória com heap normal; a memória fora do heap foi ignorada", "", "## Aplicação", "- Limite = heap + {n}00 MB de folga"]),
 ("bug", "Throttling de CPU deixou o {s} lento sem CPU alta", "Limite baixo de CPU estrangulava o {s} mesmo com uso modesto",
  "infra/kubernetes", ["## Sintomas", "- Picos de latência no {s} com CPU abaixo de 50 por cento", "", "## Causa raiz", "- O limite estava colado na requisição e o agendador estrangulava rajadas", "", "## Correção", "- Limite maior e acompanhamento da métrica de períodos estrangulados"]),
 ("decision", "Releases do {p} seguem um trem mensal", "O {p} publica em produção em trem mensal fixo, com correções urgentes fora dele",
  "process/release", ["## Decisão", "- Corte na primeira terça; o que atrasa espera o próximo trem", "", "## Justificativa", "- Previsibilidade para o suporte e para as janelas de mudança dos clientes"]),
 ("learning", "Merge request pequeno é revisado mais rápido", "MR com menos de {n}00 linhas recebe resposta no mesmo dia no {p}",
  "process/git", ["## Aprendizado", "- Mudança grande espera dias e recebe revisão rasa", "", "## Aplicação", "- Dividir por comportamento, não por arquivo; refatoração vai em MR separado"]),
 ("episodic", "Revisão de incidente: lentidão do {s}", "Linha do tempo de uma lentidão do {s} e o que mudamos no {p}",
  "process/incident", ["## Linha do tempo", "- {m}h05 alerta de latência; {m}h20 causa achada em consulta nova; {m}h40 consulta revertida", "", "## Próximos passos", "- Checklist de revisão de consultas; log de consultas lentas revisado toda semana"]),
 ("learning", "Chave de idempotência tem que durar mais que a janela de retry", "Chave que expira antes de o cliente parar de repetir deixa repetição passar no {p}",
  "domain/payments", ["## Aprendizado", "- O {s} guardava chaves por {k} minutos enquanto clientes repetiam por horas", "", "## Aplicação", "- Retenção da chave maior que o maior calendário de retry dos clientes"]),
 ("bug", "Arredondamento de moeda diferia entre o {s} e o relatório", "Totais saíam com uma unidade de diferença por dois arredondamentos distintos",
  "domain/payments", ["## Sintomas", "- O financeiro via diferença de uma unidade em algumas notas", "", "## Causa raiz", "- Um caminho arredondava para cima, o outro para o par mais próximo", "", "## Correção", "- Uma função única de arredondamento e teste nos valores de fronteira"]),
 ("decision", "Jobs agendados do {p} usam trava distribuída", "Jobs tipo cron pegam uma trava para rodar em uma instância só",
  "infra/scheduling", ["## Decisão", "- O job adquire um lease no banco antes de rodar e o renova enquanto trabalha", "", "## Justificativa", "- Escalar o deploy não pode multiplicar o job"]),
 ("bug", "Job do {s} rodou duas vezes na virada de hora", "Agenda em hora local disparou duas vezes na mudança do relógio no {p}",
  "area/time", ["## Sintomas", "- Uma exportação noturna rodou duas vezes em uma noite do ano", "", "## Causa raiz", "- A agenda estava expressa em fuso local", "", "## Correção", "- Agendas e timestamps em UTC; conversão só na borda"]),
 ("bug", "Notificação push chegava duplicada no {p}", "O cliente registrou dois ouvintes e mostrava cada notificação duas vezes",
  "area/notifications", ["## Sintomas", "- Alguns usuários recebiam cada notificação em dobro", "", "## Causa raiz", "- O ouvinte era registrado a cada montagem de tela", "", "## Correção", "- Registrar uma vez na abertura do app e remover ao encerrar"]),
 ("bug", "Build do app {p} quebrou em máquina limpa", "Lockfile e versão de ferramenta global diferiam entre notebooks e CI",
  "tool/npm", ["## Sintomas", "- Funciona na minha máquina, falha no CI", "", "## Causa raiz", "- Uma ferramenta instalada globalmente escondia a versão fixada", "", "## Correção", "- Rodar ferramentas pelos scripts do pacote e fixar versões no lockfile"]),
 ("learning", "Relevância de busca precisa de consultas julgadas", "Ajustar o {s} sem uma lista fixa de consultas só muda o problema de lugar",
  "domain/search", ["## Aprendizado", "- Um ajuste que melhorou uma consulta piorou outras {n}", "", "## Aplicação", "- Manter {k} consultas julgadas e comparar antes e depois de cada mudança"]),
 ("decision", "Relatórios do {p} são gerados de forma assíncrona", "Exportações grandes viram tarefa em segundo plano e o usuário recebe um link",
  "domain/reports", ["## Decisão", "- O que deve demorar mais de {k} segundos entra na fila e avisa quando termina", "", "## Justificativa", "- Timeouts de navegador e proxy tornam requisição longa pouco confiável"]),
]


def _slug(text: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def generate(count: int) -> list[dict]:
    rng = random.Random(SEED)
    pool = [("en", t) for t in EN] + [("pt", t) for t in PT]
    out, seen = [], set()
    i = 0
    while len(out) < count:
        lang, (typ, title, summary, tag, body) = pool[i % len(pool)]
        i += 1
        vend = rng.choice(VENDOR if lang == "pt" else VENDOR_EN)
        slots = dict(p=rng.choice(PROJECTS), s=rng.choice(SVC), n=rng.randint(3, 9), m=rng.randint(6, 11),
                     k=rng.choice([7, 10, 14, 20, 60]), v=vend)
        fill = lambda text: text.format(**slots)
        title_f = fill(title)
        slug = "-".join(_slug(title_f).split("-")[:6]) + f"-{slots['p'].split('-')[0]}"
        if slug in seen:
            slug += f"-{len(out)}"
        seen.add(slug)
        out.append({"slug": slug, "type": typ, "lang": lang, "project": slots["p"], "title": title_f,
                    "summary": fill(summary), "tags": tag, "related": "", "body": [fill(b) for b in body],
                    "supersedes": None})
    return out


def check_fillers(fillers: list[dict], questions: list[dict]) -> list[str]:
    """Problems found: a filler holding every key fact of an answerable question, or any trap string."""
    problems = []
    norm = lambda s: "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    for f in fillers:
        text = norm(" ".join([f["title"], f["summary"], f["tags"], *f["body"]]))
        for q in questions:
            if q["key_facts"] and all(any(norm(a) in text for a in alts) for alts in q["key_facts"]):
                problems.append(f"{f['slug']} holds all key facts of {q['id']}")
            for t in q["traps"]:
                if norm(t) in text:
                    problems.append(f"{f['slug']} contains trap {t!r} of {q['id']}")
    return problems


if __name__ == "__main__":
    qs = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    fs = generate(460)
    print(len(fs), "fillers,", len({f['slug'] for f in fs}), "unique slugs")
    print("\n".join(check_fillers(fs, qs)) or "check: no filler holds all key facts or any trap")
