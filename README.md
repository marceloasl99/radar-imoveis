# 🏠 Radar Imobiliário

> Plataforma local de pesquisa, coleta, organização e análise de anúncios imobiliários.

**Versão do plano:** 1.0 (Implementada)  
**Data:** 28 de outubro de 2026  
**Idioma:** Português do Brasil (pt-BR)  
**Status:** 🟢 Operacional — serviços systemd e proxy Nginx ativos  
**URL de acesso:** `http://10.0.0.120/radar/` (clientes na rede/VPN)

---

## Índice

- [Resumo executivo](#resumo-executivo)
- [Resultado esperado do MVP](#resultado-esperado-do-mvp)
- [Princípios e limites](#princípios-e-limites)
- [Arquitetura](#arquitetura)
- [Stack tecnológica](#stack-tecnológica)
- [Topologia de rede](#topologia-de-rede)
- [Modelo de dados](#modelo-de-dados)
- [Política de fontes](#política-de-fontes)
- [Fases de implementação](#fases-de-implementação)
- [Estrutura do repositório](#estrutura-do-repositório)
- [CLI e operação](#cli-e-operação)
- [Testes e critérios de aceite](#testes-e-critérios-de-aceite)
- [Segurança e implantação](#segurança-e-implantação)
- [Monitoramento e backup](#monitoramento-e-backup)
- [Riscos e mitigação](#riscos-e-mitigação)
- [Próximos passos imediatos](#próximos-passos-imediatos)
- [Referências](#referências)

---

## Resumo executivo

O **Radar Imobiliário** é um sistema modular que pesquisa anúncios em fontes configuradas e autorizadas, armazena os dados localmente, padroniza as informações, identifica anúncios repetidos, registra mudanças de preço e permite explorar os resultados em um dashboard web.

A solução **não é** um browser completo nem um robô que acesse indiscriminadamente portais. É uma plataforma com conectores independentes por fonte, capaz de usar dados obtidos via APIs oficiais, feeds, integrações autorizadas, páginas que permitam coleta automatizada ou arquivos importados manualmente.

> [!IMPORTANT]
> O projeto é modular: a interface, o banco de dados e o fluxo de coleta **não dependem de um único portal**. A mudança ou descontinuação de uma fonte não deve exigir reescrever o sistema inteiro.

---

## Resultado esperado do MVP

Ao concluir a primeira versão, será possível:

- [ ] Abrir o dashboard pelo navegador em `http://10.0.0.120/`
- [ ] Criar uma pesquisa com filtros de tipo, operação, preço e características
- [ ] Executar manualmente a coleta de fontes previamente aprovadas
- [ ] Padronizar, validar e salvar anúncios em banco de dados
- [ ] Ver resultados em tabela, abrir o anúncio original e filtrar/ordenar registros
- [ ] Exportar resultados filtrados para CSV
- [ ] Consultar data da última coleta e erros das fontes
- [ ] Executar coleta periódica em processo separado da interface
- [ ] Reiniciar automaticamente os serviços após falha ou reinicialização do Ubuntu

> [!NOTE]
> O MVP deve ser validado com **uma única fonte autorizada e estável** antes de adicionar outros conectores.

---

## Princípios e limites

### Princípios

| Princípio | Descrição |
|---|---|
| Começar pequeno | Validar ponta a ponta: coleta → normalização → banco → dashboard |
| Conectores isolados | Cada fonte tem seu próprio adaptador, configuração, testes e diagnóstico |
| Dados rastreáveis | Cada resultado guarda a fonte e o momento em que foi observado |
| Histórico em vez de sobrescrita | Mudanças de preço geram eventos históricos, nunca substituição silenciosa |
| Falhas visíveis | Interface informa problemas de coletor em vez de mostrar dados obsoletos |
| Configuração declarativa | Buscas e fontes configuráveis sem editar a lógica central |
| Segurança por padrão | Painel protegido, privilégios mínimos, segredos fora do código |
| Uso autorizado e responsável | Nenhuma etapa burla controles de acesso |

### Fora do escopo do MVP

> [!CAUTION]
> Os itens abaixo **não serão implementados** na primeira versão. Sua inclusão antes da validação da arquitetura central adicionaria complexidade sem benefício comprovado.

- Browser próprio completo ou crawling irrestrito
- Coleta de todos os imóveis de todos os grandes portais
- Contorno de CAPTCHA, login, paywall ou controles anti-bot
- Proxies residenciais ou técnicas stealth para ultrapassar restrições
- Sistema distribuído de filas, Kubernetes ou microsserviços
- Aplicativo móvel nativo ou machine learning para avaliação
- Republicação de fotografias ou cópia integral de conteúdo de portais
- Contatos pessoais de anunciantes desnecessários ao propósito

---

## Arquitetura

```
Configuração de pesquisa
        │
        ▼
Orquestrador de coleta (CLI / systemd timer)
        │
        ▼
Registro de fontes e políticas por domínio
        │
        ├──▶ Conector HTTP/HTML
        ├──▶ Conector Playwright (quando permitido e necessário)
        ├──▶ Importador CSV/JSON
        └──▶ Futuras APIs/feeds autorizados
        │
        ▼
Extração (JSON-LD → seletores CSS validados → fallback explícito)
        │
        ▼
Validação e normalização (Pydantic)
        │
        ▼
Deduplicação por anúncio + candidatos a imóvel equivalente
        │
        ▼
Persistência SQLAlchemy / SQLite
        │          │
        │          └──▶ Histórico de preço e observações
        ▼
Serviços de consulta e análise
        │
        ▼
Dashboard Streamlit
        │
        ├──▶ Busca, filtros, ordenação e tabela
        ├──▶ Gráficos e comparação por bairro
        ├──▶ Histórico, favoritos e exportação
        └──▶ Estado das fontes e histórico de execuções
```

### Separação entre processos

| Processo | Responsabilidade |
|---|---|
| **Dashboard** | Lê e consulta dados; solicita coleta via comando/registro controlado |
| **Coletor (CLI)** | Executa uma pesquisa, grava resultados e encerra com código de saída |
| **Agendador** | `systemd timer` aciona o coletor em horários definidos |
| **Banco** | Persistência central compartilhada por dashboard e coletor |

---

## Stack tecnológica

| Camada | Escolha | Justificativa |
|---|---|---|
| Sistema operacional | Ubuntu Server 24.04 LTS | Ambiente de execução do serviço |
| Linguagem | Python 3.12 | Ecossistema maduro para coleta e análise |
| Interface | Streamlit multipágina | Tabelas, formulários e gráficos sem frontend separado |
| Proxy web | Nginx (porta TCP 80) | Publica o dashboard no IP VPN sem expor porta interna |
| Coleta HTTP | HTTPX | Requisições, timeouts e controle explícito |
| Parsing HTML | Beautiful Soup 4 + lxml | Extração de HTML tradicional |
| Navegador | Playwright para Python | Somente quando necessário e permitido |
| Dados estruturados | JSON-LD / schema.org | Preferido antes de seletores frágeis |
| Validação | Pydantic | Valida campos normalizados e aponta erros de extração |
| Persistência | SQLAlchemy 2.x + SQLite | Consultas estruturadas + caminho de migração para PostgreSQL |
| Análises | Pandas | Tratamento e exportação tabular |
| Gráficos | Plotly | Gráficos interativos de preço e preço/m² |
| Agendamento | systemd timers | Coleta separada do processo do dashboard |
| Logs | `logging` Python | Auditoria operacional e diagnóstico |
| Testes | pytest | Testes unitários, de integração e regressão dos conectores |
| Qualidade | Ruff + tipagem gradual | Estilo e erros comuns detectados cedo |
| Controle de versão | Git | Histórico de alterações e recuperação |
| Migrações | Alembic | Mudanças de esquema repetíveis desde o início |

> [!TIP]
> **Evolução futura (não no MVP):** Scrapy quando a escala crescer; PostgreSQL com múltiplos usuários concorrentes; FastAPI se surgir necessidade de API separada; Docker como conveniência de empacotamento.

---

## Topologia de rede

```
Navegador do usuário (conectado à VPN)
        │
        │ HTTP via VPN: http://10.0.0.120/ (TCP 80)
        ▼
Nginx escutando em 10.0.0.120:80
        │
        │ proxy reverso local
        ▼
Streamlit em 127.0.0.1:8501
        │
        ▼
Serviços Python / banco SQLite em disco
```

> [!WARNING]
> Antes de configurar qualquer bind ou regra de firewall, **confirmar** com `ip address` e `ip route` que `10.0.0.120` está realmente atribuído ao servidor. Se for apenas o gateway VPN, identificar e documentar o IP correto do servidor.

### Regras obrigatórias de rede

1. Streamlit escuta **somente** em `127.0.0.1:8501` — a porta 8501 não pode ficar exposta na rede
2. Nginx escuta em `10.0.0.120:80` **após** confirmar que o endereço está atribuído ao servidor
3. Firewall permite TCP 80 **apenas pela interface/sub-rede VPN** — não na interface pública
4. A porta 80 da interface pública **não deve** ser exposta à internet
5. Preservar suporte a WebSocket exigido pelo Streamlit na configuração Nginx
6. Não executar Streamlit nem qualquer serviço da aplicação como `root`

### Configuração Nginx de referência

```nginx
server {
    listen 10.0.0.120:80;
    server_name 10.0.0.120;

    client_max_body_size 10m;

    location / {
        proxy_pass http://127.0.0.1:8501;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 86400;
        proxy_send_timeout 86400;
    }
}
```

> [!CAUTION]
> Esse bloco é uma **referência**, não uma ordem para sobrescrever a configuração existente. Executar `nginx -t` antes de qualquer `reload` ou `restart`. Preservar virtual hosts não relacionados ao projeto.

---

## Modelo de dados

### Tabelas principais

#### `sources` — Conectores e políticas

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | PK | Identificador interno |
| `name` | text | Nome da fonte |
| `domain` | text | Domínio da fonte |
| `connector_type` | enum | `http_html`, `playwright`, `api`, `feed`, `import` |
| `status` | enum | `pending_review`, `approved`, `paused`, `blocked_by_policy`, `broken` |
| `terms_url` | text | URL dos termos de uso revisados |
| `permission_notes` | text | Notas sobre permissões e restrições |
| `policy_reviewed_at` | timestamp | Data da última revisão |
| `default_delay_seconds` | int | Atraso entre requisições |
| `max_concurrency` | int | Limite de concorrência por domínio |
| `last_success_at` | timestamp | Última coleta bem-sucedida |
| `last_error_at` | timestamp | Último erro registrado |
| `created_at`, `updated_at` | timestamp | Controle de auditoria |

> [!IMPORTANT]
> Uma fonte com `status = pending_review` **nunca pode ser coletada**. Toda nova fonte começa nesse estado.

#### `search_profiles` — Pesquisas configuradas

| Campo | Descrição |
|---|---|
| `operation` | `sale` ou `rent` |
| `property_type` | apartamento, casa, terreno, comercial, outro |
| `state`, `city`, `neighborhoods` | Localização |
| `price_min`, `price_max` | Faixa de preço |
| `area_min_m2`, `area_max_m2` | Faixa de área |
| `bedrooms_min`, `bathrooms_min`, `parking_min` | Características mínimas |
| `keywords_include`, `keywords_exclude` | Palavras-chave |
| `schedule_enabled` | Se a pesquisa é agendada automaticamente |

#### `collection_runs` — Histórico de execuções

| Campo | Descrição |
|---|---|
| `status` | `queued`, `running`, `success`, `partial`, `failed`, `cancelled` |
| `pages_visited`, `items_found` | Métricas de coleta |
| `items_created`, `items_updated`, `items_rejected` | Resultado por categoria |
| `http_errors`, `parse_errors` | Diagnóstico de falhas |
| `triggered_by` | `manual`, `timer`, `system` |

#### `listings` — Anúncios coletados

| Grupo | Campos |
|---|---|
| Identificação | `source_id`, `external_id`, `canonical_url`, `title` |
| Operação | `operation`, `property_type` |
| Valores | `price`, `rent_price`, `condo_fee`, `property_tax`, `price_per_m2` |
| Características | `area_useful_m2`, `area_total_m2`, `bedrooms`, `bathrooms`, `parking_spaces` |
| Localização | `state`, `city`, `neighborhood`, `address_public` |
| Rastreamento | `first_seen_at`, `last_seen_at`, `status`, `data_completeness` |

#### `listing_snapshots` — Histórico de preços

Registra evolução dos campos ao longo do tempo. Um snapshot é criado a cada alteração relevante (preço, área, status).

#### Tabelas futuras

- `favorites` — Anúncios favoritos e notas do usuário
- `property_clusters` — Agrupamento de anúncios que podem ser o mesmo imóvel
- `duplicate_candidates` — Pares similares e nível de confiança
- `alerts` / `alert_events` — Critérios e histórico de alertas

### Regras de normalização

| Regra | Detalhe |
|---|---|
| Preços | Números (int ou decimal), nunca strings formatadas como `"R$ 500 mil"` |
| Área | Metros quadrados; preservar útil e total separadamente |
| Campos desconhecidos | `NULL`, nunca zero por padrão |
| Quartos | `0` somente se a fonte indicar explicitamente zero; desconhecido é `NULL` |
| Horários | UTC no banco; `America/Sao_Paulo` na interface |
| Preço/m² | Calculado somente quando preço e área válida disponíveis |
| Valores distintos | Preço de venda, aluguel, condomínio e IPTU sempre separados |

---

## Política de fontes

### Estados de uma fonte

```
pending_review ──▶ approved ──▶ paused
                           └──▶ blocked_by_policy
                           └──▶ broken
```

### Ordem de preferência para obtenção de dados

1. **API oficial/documentada** com acesso autorizado
2. **Feed, exportação ou integração** disponibilizada pela fonte
3. **Integração autorizada por escrito** com imobiliária/portal
4. **Coleta HTML** de páginas compatíveis com os termos aplicáveis
5. **Importação manual** de CSV, Excel ou JSON

### Grandes portais — status inicial obrigatório

| Portal | Status inicial | Motivo |
|---|---|---|
| OLX | `pending_review` | Termos proíbem robôs e coleta sem autorização |
| ZAP / VivaReal | `pending_review` | Termos próprios a serem verificados |
| QuintoAndar | `pending_review` | Proíbe scraping sem autorização por escrito |

> [!WARNING]
> Não criar conectores ativos para esses portais até que o método de acesso esteja documentado como autorizado. Verificar sempre a versão mais recente dos termos.

### Política operacional por domínio

O coletor deve:

- Identificar-se com User-Agent honesto e contato técnico
- Consultar e respeitar o `robots.txt` como verificação operacional (não como autorização legal)
- Aplicar timeouts, atraso entre requisições e limite de concorrência por domínio
- Em caso de `403`, `429`, CAPTCHA ou bloqueio: **registrar e parar** — nunca tentar contornar
- Não capturar dados pessoais (telefones, e-mails) sem necessidade e base legal
- Não armazenar fotografias nem cópias integrais de anúncios no MVP

---

## Fases de implementação

```mermaid
flowchart LR
    F0["Fase 0\nInventário\ne decisões"] --> F1
    F1["Fase 1\nEsqueleto\ne persistência"] --> F2
    F2["Fase 2\nDashboard com\ndados de demo"] --> F3
    F3["Fase 3\nPrimeiro conector\nautorizado"] --> F4
    F4["Fase 4\nHistórico,\ndedup e qualidade"] --> F5
    F5["Fase 5\nImplantação\ncomo serviço"] --> F6
    F6["Fase 6\nExpansão\nde fontes"] --> F7
    F7["Fase 7\nRecursos\navançados"]
```

### Fase 0 — Inventário e decisões

**Objetivos:**
- Confirmar ambiente Ubuntu (versão, Python, CPU/RAM/disco, usuário)
- Verificar se `10.0.0.120` está atribuído ao servidor na interface VPN
- Verificar porta TCP 80, Nginx existente e regras de firewall *sem modificar nada*
- Confirmar acesso por um cliente VPN

**Entregas:**
- Relatório de ambiente e dependências
- Repositório Git inicial com `.gitignore` e `README.md`
- Registro de fontes candidatas com estado `pending_review`

**Critério de aceite:** nenhuma coleta executada antes de fonte aprovada; relatório identifica IP VPN real e estado do firewall sem alterações destrutivas

---

### Fase 1 — Esqueleto e persistência

**Objetivos:**
- Criar pacote Python instalável com `pyproject.toml`
- Configuração via variáveis de ambiente (`.env.example` sem segredos)
- SQLAlchemy + Alembic + esquema de banco
- Logs estruturados

**Entregas:**
- Modelos e migrações versionadas
- CLI: `radar db upgrade`, `radar sources list`, `radar healthcheck`
- Ambiente de desenvolvimento e testes configurado
- Testes para normalização básica de preço/área

**Critério de aceite:** banco inicializa; migrações aplicam em base vazia; `pytest` e `ruff` passam

---

### Fase 2 — Dashboard com dados de demonstração

**Objetivos:** desenvolver interface *antes* de conectar coleta web real

**Entregas:**
- Página: visão geral com indicadores
- Página: pesquisa com filtros e tabela paginada e ordenável
- Página: análise com gráficos de preço e preço/m²
- Página: fontes e execuções
- Exportação CSV com proteção contra injeção de fórmulas

**Critério de aceite:** demonstração funcional com dados sintéticos **claramente identificados como fictícios**

---

### Fase 3 — Primeiro conector autorizado

**Objetivos:** fazer um conector de ponta a ponta para uma imobiliária local, feed ou outra fonte **aprovada**

**Entregas:**
- Interface comum dos conectores (`base.py`)
- Extração por JSON-LD ou seletores CSS com testes e fixtures
- Validação Pydantic dos campos extraídos
- Salvamento idempotente (mesma URL da mesma fonte = mesma linha)
- Diagnósticos: campos ausentes, itens rejeitados, falhas HTTP

**Critério de aceite:** amostra manual de anúncios valida precisão dos campos essenciais; fonte `pending_review` não pode ser executada; `403`/`429` suspendem o conector sem bypass

---

### Fase 4 — Histórico, deduplicação e confiabilidade

**Objetivos:** registrar alterações e lidar com dados repetidos ou incompletos

**Entregas:**
- Snapshots de preço (criados apenas em alterações relevantes)
- Cálculo de preço/m² com tratamento de nulos
- Detecção de duplicados *na mesma fonte* por URL/ID estável
- Candidatos a duplicidade *entre fontes* sem fusão automática
- Política documentada para anúncios possivelmente inativos

**Critério de aceite:** falha transitória não remove anúncios nem gera falsas quedas de preço

---

### Fase 5 — Implantação como serviço

**Objetivos:** executar continuamente no Ubuntu externo e publicar pela VPN na porta 80

**Entregas:**

| Item | Detalhe |
|---|---|
| Usuário de sistema | `radar` sem login interativo |
| Diretórios | Código em `/opt/radar-imobiliario/app`; dados em `/var/lib/radar-imobiliario/`; config em `/etc/radar-imobiliario/` |
| `radar-dashboard.service` | Streamlit em `127.0.0.1:8501`, reinicia em falha, roda como `radar` |
| `radar-collect.service` | Executa coleta e termina |
| `radar-collect.timer` | Aciona coleta em horários configurados |
| Nginx | Escuta em `10.0.0.120:80` (após confirmar IP), proxy para Streamlit com WebSocket |
| Firewall | TCP 80 apenas pela VPN; SSH preservado; interface pública não exposta |
| Backup | SQLite consistente (com WAL), rotacionado, com teste de restauração |

**Critério de aceite:** após reinicialização, Nginx e dashboard sobem automaticamente; `http://10.0.0.120/` funciona via VPN; porta 8501 não exposta; interface pública sem acesso ao dashboard

---

### Fase 6 — Expansão de fontes

**Objetivos:** adicionar conectores, um de cada vez, com revisão completa

**Entregas:**
- Checklist de revisão por domínio (termos, método, limites, data de revisão)
- Testes e fixtures por conector
- Monitoramento de regressão quando layout mudar

**Critério de aceite:** nenhuma fonte habilitada sem teste, revisão de política e limites operacionais definidos

---

### Fase 7 — Recursos avançados (opcional)

- Favoritos e anotações pessoais
- Alertas de queda de preço e anúncios novos (Telegram / e-mail)
- Mapa com localização aproximada (quando dados e licença permitirem)
- Importação de planilhas CSV/Excel
- Comparação lado a lado de imóveis
- PostgreSQL (quando concorrência ou volume justificarem)
- FastAPI (quando surgir demanda real de API separada)
- Scrapy (para coleta HTTP em grande escala, se aplicável)

---

## Estrutura do repositório

```
radar-imobiliario/
├── README.md
├── pyproject.toml
├── uv.lock                          # ou lockfile equivalente
├── .env.example                     # sem segredos reais
├── .gitignore
├── alembic.ini
├── alembic/
│   └── versions/
├── config/
│   ├── sources.example.yaml         # cadastro de fontes (exemplo)
│   └── search_profiles.example.yaml
├── src/
│   └── radar/
│       ├── __init__.py
│       ├── settings.py
│       ├── logging_config.py
│       ├── cli.py
│       ├── models/
│       │   ├── listing.py
│       │   ├── source.py
│       │   ├── search_profile.py
│       │   └── collection_run.py
│       ├── db/
│       │   ├── engine.py
│       │   ├── repositories.py
│       │   └── migrations.py
│       ├── domain/
│       │   ├── normalization.py
│       │   ├── deduplication.py
│       │   ├── pricing.py
│       │   └── policies.py
│       ├── collectors/
│       │   ├── base.py              # interface comum
│       │   ├── registry.py
│       │   ├── http_html.py
│       │   ├── playwright_html.py
│       │   └── imports.py
│       ├── sources/
│       │   └── example_authorized_source.py
│       ├── services/
│       │   ├── collection_service.py
│       │   ├── search_service.py
│       │   ├── history_service.py
│       │   └── export_service.py
│       └── dashboard/
│           ├── app.py
│           └── pages/
│               ├── 1_Pesquisa.py
│               ├── 2_Analise.py
│               ├── 3_Historico.py
│               └── 4_Fontes_e_execucoes.py
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── fixtures/                    # snapshots HTML locais para testes
│   └── test_source_contract.py
├── deploy/
│   ├── systemd/
│   │   ├── radar-dashboard.service
│   │   ├── radar-collect.service
│   │   └── radar-collect.timer
│   └── nginx/
│       └── radar-imobiliario.conf   # referência; validar antes de aplicar
├── scripts/
│   ├── backup.sh
│   └── healthcheck.sh
└── docs/
    ├── ARCHITECTURE.md
    ├── SOURCE_POLICY.md
    ├── OPERATIONS.md
    └── DATA_MODEL.md
```

> [!NOTE]
> A estrutura é uma referência, não uma obrigação de criar arquivos vazios. Criar módulos apenas quando houver implementação real. O banco SQLite fica em `/var/lib/radar-imobiliario/`, **nunca dentro do repositório**.

---

## CLI e operação

| Comando | Descrição |
|---|---|
| `radar db upgrade` | Aplicar migrações pendentes |
| `radar sources list` | Listar fontes e seus estados |
| `radar sources validate <source>` | Validar configuração sem coletar |
| `radar collect --source <id> --profile <id> --dry-run` | Testar extração sem persistir |
| `radar collect --source <id> --profile <id>` | Executar coleta real |
| `radar runs list` | Listar execuções e seus resultados |
| `radar export --profile <id> --format csv` | Exportar resultados |
| `radar healthcheck` | Validar banco, configuração e serviço |

### Comandos de operação no servidor

```bash
# Status dos serviços
systemctl status radar-dashboard nginx

# Logs em tempo real
journalctl -u radar-dashboard -f
journalctl -u radar-collect -n 100 --no-pager

# Validar configuração Nginx antes de recarregar
sudo nginx -t

# Recarregar Nginx após validação
sudo systemctl reload nginx

# Verificar IP VPN do servidor
ip address show
ip route
```

---

## Testes e critérios de aceite

### Cobertura de testes

**Unitários:**
- Conversão de preços brasileiros: `R$ 520.000`, `R$ 2.500/mês`, formatos com ponto/vírgula
- Conversão de áreas e identificação de campos ausentes
- Normalização de bairros, tipos e operações
- Cálculo de preço/m² com valores nulos e inválidos
- Regras de deduplicação (sem combinar anúncios de fontes distintas automaticamente)
- Regras de atualização de status após falhas repetidas

**Conectores:**
- Sucesso com fixture HTML local
- HTML alterado (campo não encontrado)
- JSON-LD inválido ou ausente
- Timeout, `403`, `429`
- Fonte `pending_review` não deve coletar
- Bloqueio CAPTCHA provoca parada, não bypass

**Banco:**
- Inserção idempotente (mesma URL = mesma linha, não duplicata)
- Histórico criado quando preço muda
- Transações e recuperação após exceção
- Paginação e filtros combinados
- CSV sem injeção de fórmulas (`=`, `+`, `-`, `@`)

### Critérios de aceite do MVP

- [ ] Instalar em Ubuntu seguindo exclusivamente este README
- [ ] Rodar como usuário sem privilégios (`radar`)
- [ ] Dashboard sobe automaticamente com systemd após reinicialização
- [ ] Coleta manual funciona por CLI e deixa registro da execução
- [ ] Uma fonte autorizada extrai e persiste anúncios de teste válidos
- [ ] Coleta repetida não duplica linha da mesma fonte/URL
- [ ] Mudança de preço registrada no histórico (`listing_snapshots`)
- [ ] Filtros e ordenação principais funcionam
- [ ] CSV exporta corretamente os dados filtrados (sem fórmulas perigosas)
- [ ] Falha de fonte não marca automaticamente todos os anúncios como inativos
- [ ] Fonte `pending_review` ou `blocked_by_policy` não pode ser executada
- [ ] Logs identificam cada execução sem expor segredos
- [ ] Backup e restauração do banco foram testados
- [ ] `http://10.0.0.120/` acessível via VPN e confirmado a partir de cliente externo
- [ ] Porta 8501 não exposta na rede
- [ ] Interface pública do servidor não acessa o dashboard

---

## Segurança e implantação

### Diretórios do sistema

| Diretório | Conteúdo |
|---|---|
| `/opt/radar-imobiliario/app` | Código-fonte |
| `/opt/radar-imobiliario/venv` | Ambiente virtual Python |
| `/var/lib/radar-imobiliario/` | Banco SQLite e dados persistentes |
| `/etc/radar-imobiliario/` | Configuração sem segredos |
| `arquivo .env protegido` | Segredos com permissões restritivas |

### Checklist de publicação na porta 80

> [!CAUTION]
> Executar como plano, não como comandos para copiar cegamente. Validar cada premissa antes de aplicar.

1. Confirmar que `10.0.0.120` aparece em `ip address show` e identificar interface VPN
2. Confirmar que nenhum serviço usa TCP 80 e identificar configurações Nginx existentes
3. Instalar Nginx **somente** se ainda não instalado; preservar virtual hosts não relacionados
4. Configurar Streamlit em `127.0.0.1:8501` e testar localmente
5. Adicionar virtual host Nginx com suporte a WebSocket e cabeçalhos de proxy
6. Validar sintaxe: `sudo nginx -t`
7. Configurar firewall para TCP 80 apenas pela interface/sub-rede VPN identificada
8. Testar `curl -I http://127.0.0.1:8501/` e `curl -I http://10.0.0.120/` no servidor
9. Testar interface completa num navegador conectado à VPN
10. Confirmar que interface pública não expõe o dashboard

### Segurança da aplicação

- Sem credenciais de portais no código — usar variáveis de ambiente ou arquivo protegido
- Validar URLs/domínios antes da coleta (impedir uso como proxy para hosts arbitrários)
- Consultas SQL sempre parametrizadas, nunca concatenadas
- Limitar tamanho de uploads e validar conteúdo de arquivos importados
- Não aceitar execução de código pela interface
- Não logar tokens, cookies, senhas ou dados pessoais sensíveis
- Backups automatizados com teste periódico de restauração

---

## Monitoramento e backup

### Métricas por execução

Por fonte/execução, registrar:
- Início/fim, duração e status
- Páginas consultadas, anúncios extraídos, criados, atualizados e rejeitados
- Contagem de erros HTTP e de parsing
- Motivo resumido de falha e versão do conector

### Alertas operacionais (Fase 5+)

- Fonte falhando repetidamente
- Coleta gerando zero itens quando normalmente encontra itens
- Percentual de campos ausentes aumentando abruptamente
- Serviço do dashboard indisponível
- Backup diário falhando

### Backup do banco SQLite

```bash
# Cópia consistente com WAL ativo
sqlite3 /var/lib/radar-imobiliario/radar.db ".backup '/var/backups/radar/radar-$(date +%Y%m%d).db'"

# Manter últimas N cópias (configurar em scripts/backup.sh)
# Testar restauração periodicamente
```

> [!WARNING]
> Não copiar cegamente apenas o arquivo `.db` principal enquanto houver escrita ativa com WAL. Usar o comando `.backup` do SQLite ou `VACUUM INTO` para cópia consistente.

---

## Riscos e mitigação

| Risco | Impacto | Mitigação |
|---|---|---|
| Termos de portal não permitem o uso | Alto | Não habilitar; buscar API/feed/contrato ou importação manual |
| CAPTCHA, `403` ou `429` | Médio | Suspender e registrar; nunca contornar proteção |
| Mudança no HTML da fonte | Médio | Conector isolado, fixtures, testes de regressão |
| Dados incorretos extraídos | Alto | Validação Pydantic, campos `NULL`, amostragem manual |
| Anúncios repetidos | Baixo | Chave por fonte/URL; candidatos a duplicidade interportais |
| Anúncio removido por falha transitória | Médio | Status inativo apenas após evidência repetida com fonte saudável |
| Banco bloqueado por múltiplas escritas | Médio | Transações curtas; migrar para PostgreSQL se necessário |
| Acesso remoto exposto | Alto | Bind em localhost; publicação apenas pela VPN |
| Crescimento de complexidade/custo | Médio | Evitar proxies e infra distribuída até necessidade comprovada |
| Perda do banco | Alto | Backup consistente com teste de restauração |

---

## Próximos passos imediatos

### Passo 1 — Inspecionar o servidor (sem modificar nada)

```bash
# Versão do Ubuntu e Python disponível
lsb_release -a
python3 --version

# IP e interfaces de rede — confirmar 10.0.0.120
ip address show
ip route

# Porta 80 e Nginx
sudo ss -tlnp | grep ':80'
sudo nginx -v 2>/dev/null || echo "Nginx não instalado"
sudo nginx -t 2>/dev/null

# Firewall
sudo ufw status verbose 2>/dev/null || sudo iptables -L -n 2>/dev/null

# Recursos
free -h && df -h /
```

### Passo 2 — Criar o repositório Git

```bash
mkdir radar-imobiliario && cd radar-imobiliario
git init
# Criar .gitignore incluindo: *.db, .env, __pycache__, venv/, *.pyc
```

### Passo 3 — Executar a Fase 0

Documento de inventário confirmando:
- Versão Ubuntu e Python
- IP VPN real do servidor (confirmado por `ip address`)
- Interface VPN e sub-rede
- Estado do Nginx e firewall (sem alterações)
- Acesso de cliente VPN testado

### Passo 4 — Fase 1: esqueleto e banco

```bash
python3 -m venv venv
source venv/bin/activate
pip install httpx "beautifulsoup4[lxml]" pydantic sqlalchemy alembic \
            pandas plotly streamlit pytest ruff
```

### Passo 5 — Fase 2: dashboard com dados de demonstração

Rodar localmente primeiro:

```bash
streamlit run src/radar/dashboard/app.py \
  --server.address 127.0.0.1 --server.port 8501
```

Validar interface antes de conectar qualquer coletor real.

### Passo 6 — Selecionar primeira fonte autorizada

Identificar uma **imobiliária local** ou outro portal com política clara de coleta autorizada. Registrar no banco como `pending_review`, revisar os termos, documentar a revisão e somente então mudar para `approved`.

### Passo 7 — Implantar como serviço (Fase 5)

Somente após validar o pipeline completo localmente:
1. Criar usuário `radar`
2. Instalar arquivos em `/opt/` e `/var/lib/`
3. Habilitar serviços systemd
4. Configurar Nginx (após confirmar IP VPN)
5. Ajustar firewall
6. Testar `http://10.0.0.120/` a partir de cliente VPN

---

## Referências

| Documentação | Link |
|---|---|
| Python — ambientes virtuais | https://docs.python.org/3/library/venv.html |
| Streamlit — arquitetura | https://docs.streamlit.io/develop/concepts/architecture/architecture |
| Streamlit — `config.toml` e porta | https://docs.streamlit.io/develop/api-reference/configuration/config.toml |
| Playwright para Python — instalação | https://playwright.dev/python/docs/intro |
| Playwright — navegadores e dependências | https://playwright.dev/python/docs/browsers |
| SQLAlchemy ORM | https://docs.sqlalchemy.org/en/20/orm/ |
| Alembic — migrações | https://alembic.sqlalchemy.org/en/latest/ |
| Scrapy — AutoThrottle (Fase futura) | https://docs.scrapy.org/en/latest/topics/autothrottle.html |
| Ubuntu — firewall | https://documentation.ubuntu.com/security/security-features/network/firewall/ |
| RFC 9309 — Robots Exclusion Protocol | https://www.rfc-editor.org/rfc/rfc9309.html |
| LGPD — Lei nº 13.709/2018 | https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm |
| QuintoAndar — Termos e Condições | https://publicfiles.quintoandar.com.br/termos-condicoes.pdf |
| ZAP+ — Termos e Condições Gerais | https://ajuda.olx.com.br/public/Termos_e_Condicoes_Gerais_de_Uso_do_Zap_14022025_el_d5882cda8f.pdf |
| OLX — Central de ajuda | https://ajuda.olx.com.br/ |

> [!NOTE]
> A documentação e os termos dos provedores devem ser revistos novamente no momento da implementação. Versões, requisitos e permissões mudam. Este documento não constitui parecer jurídico.

---

## Decisão técnica final

Para o MVP:

> **Python + Streamlit + HTTPX/Beautiful Soup + Pydantic + SQLAlchemy/SQLite + Alembic + pytest + Ruff + systemd timers + Nginx**

- Nginx publica o painel na porta 80 do IP VPN `10.0.0.120` **após confirmar** que esse IP pertence ao servidor
- Streamlit fica restrito a `127.0.0.1:8501`
- Playwright entra somente quando necessário **e** autorizado
- PostgreSQL, FastAPI e Scrapy são caminhos de evolução, não pré-requisitos

---

*Documento gerado em 28 de outubro de 2026. Atualizar a cada fase concluída.*
