# 🏠 Radar Imobiliário

Plataforma local para pesquisar, coletar, normalizar, pontuar e explorar anúncios de imóveis à venda e para aluguel na cidade de São Paulo.

O sistema coleta anúncios de fontes autorizadas (portais e imobiliárias), padroniza os dados, descarta o que não é plausível, marca a qualidade de cada registro, identifica o mesmo imóvel anunciado em fontes diferentes e calcula um **score de oportunidade** para facilitar a seleção dentro de uma base grande. O resultado aparece em um dashboard web com tabela filtrável, paginação e exportação CSV.

> **Meta da versão 2.0:** chegar a cerca de **100 mil anúncios** com seleção por qualidade e precisão.

---

## Capturas de tela (dados fictícios)

> **Nota:** Todas as capturas abaixo foram geradas com **dados fictícios de demonstração** (comando `radar demo`), não representando anúncios ou preços reais.

### Explorar
![Tela Explorar — dados fictícios](docs/screenshots/explorar.png)

### Mapa com seleção por região
![Tela Mapa — dados fictícios](docs/screenshots/mapa.png)

### Análise de Mercado
![Tela Mercado — dados fictícios](docs/screenshots/mercado.png)

### Administração
![Tela Administração — dados fictícios](docs/screenshots/administracao.png)

---

## Sumário

- [Funcionalidades](#funcionalidades)
- [Arquitetura](#arquitetura)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Requisitos](#requisitos)
- [Instalação](#instalação)
- [Configuração](#configuração)
- [Uso da linha de comando](#uso-da-linha-de-comando)
- [Dashboard](#dashboard)
- [Fontes e políticas de conformidade](#fontes-e-políticas-de-conformidade)
- [Modelo de dados](#modelo-de-dados)
- [Regras de normalização e qualidade](#regras-de-normalização-e-qualidade)
- [Score de oportunidade](#score-de-oportunidade)
- [Ciclo de vida dos anúncios](#ciclo-de-vida-dos-anúncios)
- [Deduplicação entre fontes](#deduplicação-entre-fontes)
- [Implantação em produção](#implantação-em-produção)
- [Operação e monitoramento](#operação-e-monitoramento)
- [Backup e restauração](#backup-e-restauração)
- [Testes e qualidade de código](#testes-e-qualidade-de-código)
- [Migrações do banco](#migrações-do-banco)
- [Solução de problemas](#solução-de-problemas)
- [Princípios e limites](#princípios-e-limites)
- [Roteiro](#roteiro)
- [Histórico de versões](#histórico-de-versões)

---

## Funcionalidades

| Área | O que faz |
|---|---|
| **Coleta** | Conectores para Lopes, Chaves na Mão, imobiliárias genéricas (sitemap e JSON-LD), fixtures de demonstração e navegador headless opcional |
| **Normalização** | Preço em centavos, área em m², bairro canônico de São Paulo, rua separada, tipo de imóvel inferido, título padronizado |
| **Validação** | Faixas plausíveis de preço, área e preço/m² com alertas (`quality_flags`) e nota de qualidade de 0 a 1 |
| **Enriquecimento** | Visita a página de detalhe dos anúncios incompletos para preencher condomínio, IPTU, banheiros, suítes, rua e coordenadas |
| **Histórico** | Snapshot a cada alteração de preço, sem sobrescrever o histórico |
| **Ciclo de vida** | Anúncio não visto em coletas saudáveis passa a `possibly_inactive` e depois `inactive`; reaparecendo volta a `active` |
| **Duplicatas** | Pares do mesmo imóvel em fontes diferentes, com confiança e motivo, sem fusão automática |
| **Score** | Nota de 0 a 100 combinando desconto frente à mediana do bairro, qualidade, frescor e quedas de preço |
| **Busca** | Filtros por operação, tipo, bairro, preço, área, quartos, vagas, qualidade e score, além de busca livre (FTS5) |
| **Saúde das fontes** | Estado `ok`, `low`, `empty`, `error` e contagem de execuções vazias consecutivas |
| **Exportação** | CSV seguro contra injeção de fórmulas em planilhas |

---

## Arquitetura

```
 Agendador (systemd timers)  ──►  radar collect --all   ──►  Conectores (um por fonte)
                                                                  │
                                                                  ▼
                                              Normalização + validação + título
                                                                  │
                                                                  ▼
                              Persistência em lotes (SQLite WAL, upsert idempotente)
                                                                  │
                     ┌────────────────────────────────────────────┼────────────────────────┐
                     ▼                                            ▼                        ▼
           Ciclo de vida (inativação)               Duplicatas entre fontes       Pontuação (score)
                     │                                            │                        │
                     └────────────────────────────────────────────┴────────────────────────┘
                                                                  │
                                                                  ▼
                                     Dashboard Streamlit (proxy Nginx, só via VPN)
```

### Processos separados

| Processo | Responsabilidade |
|---|---|
| **Dashboard** (`radar-dashboard.service`) | Somente leitura do banco e disparo de coleta em processo filho |
| **Coletor** (`radar-collect.service`) | Executa uma varredura, grava e encerra com código de saída |
| **Varredura semanal** (`radar-collect-weekly.service`) | Inclui fontes vazias e roda manutenção completa |
| **Enriquecimento** | Executado após a coleta diária, com limite por execução |
| **Banco** | SQLite em modo WAL, compartilhado entre dashboard e coletor |

### Camadas do código

| Camada | Pasta | Papel |
|---|---|---|
| Domínio | `src/radar/domain/` | Regras puras: normalização, geografia de SP, validação, deduplicação, pontuação, políticas |
| Modelos | `src/radar/models/` | Tabelas SQLAlchemy |
| Banco | `src/radar/db/` | Engine, repositórios, FTS5 e migrações |
| Coletores | `src/radar/collectors/` | Adaptadores por fonte e montagem padronizada de itens |
| Serviços | `src/radar/services/` | Orquestração da coleta, enriquecimento, manutenção e exportação |
| Interface | `src/radar/dashboard/` | Páginas Streamlit |
| CLI | `src/radar/cli.py` | Comando `radar` |

---

## Estrutura do repositório

```
radar-imobiliario/
├── README.md
├── pyproject.toml              # dependências e configuração do ruff e do pytest
├── alembic.ini                 # configuração das migrações
├── alembic/
│   ├── env.py
│   └── versions/
│       ├── 0001_baseline.py          # esquema original (v1.0)
│       ├── 0002_quality_scale.py     # qualidade, duplicatas, índices, FTS5 e limpeza de dados
│       └── 0003_usability.py         # marcações, regiões, buscas salvas, notificações e índice geográfico
├── .env.example                # variáveis de ambiente sem segredos
├── .streamlit/config.toml      # tema escuro e opções do servidor
├── src/radar/
│   ├── cli.py                  # comandos: db, sources, collect, enrich, maintain, runs, healthcheck
│   ├── settings.py             # configurações (prefixo RADAR_)
│   ├── logging_config.py
│   ├── models/                 # Source, SearchProfile, CollectionRun, Listing, ListingSnapshot, DuplicateCandidate
│   ├── db/                     # engine.py, repositories.py, fts.py, migrations.py
│   ├── domain/
│   │   ├── geo_sp.py           # bairros e distritos de SP, aliases, separação rua/bairro
│   │   ├── geo_regions.py      # centroides de SP, polígono/círculo (GeoJSON) e filtro por região
│   │   ├── normalization.py    # preço, área, inteiros, tipo, título, URL canônica, hash
│   │   ├── validation.py       # faixas plausíveis, flags e quality_score
│   │   ├── deduplication.py    # pontuação de pares entre fontes
│   │   ├── scoring.py          # score de oportunidade e mediana por bairro
│   │   └── policies.py         # regra de status das fontes
│   ├── collectors/
│   │   ├── base.py             # interface comum e CollectionResult
│   │   ├── common.py           # build_item: monta e valida um anúncio padronizado
│   │   ├── http_html.py        # cliente HTTP com delays, timeouts e bloqueio 403/429
│   │   ├── jsonld.py           # extração de JSON-LD, meta tags e texto
│   │   ├── lopes_collector.py
│   │   ├── chavesnamao_collector.py
│   │   ├── generic_collector.py  # sitemap → detalhe; fallback para cards
│   │   ├── browser_collector.py  # Playwright (opcional, sob demanda)
│   │   ├── fixture_source.py     # HTML local para testes e demonstração
│   │   └── registry.py           # escolhe o coletor pelo tipo ou domínio
│   ├── services/
│   │   ├── collection_service.py   # execução, persistência, ciclo de vida, saúde
│   │   ├── enrichment_service.py   # visita páginas de detalhe
│   │   ├── maintenance_service.py  # renormalização, duplicatas, pontuação
│   │   ├── export_service.py       # CSV seguro
│   │   ├── filters.py              # filtros serializáveis (Explorar, Mapa e buscas salvas)
│   │   ├── user_service.py         # marcações, regiões, buscas salvas e notificações
│   │   ├── alert_service.py        # geração de alertas dentro do app
│   │   └── import_service.py       # importação manual CSV/Excel e carga de demonstração
│   └── dashboard/
│       ├── app.py                  # ponto de entrada e menu superior (st.navigation)
│       ├── common.py               # sessão, filtros laterais, tabela e ficha do imóvel
│       └── views/                  # explorar, mapa, minha_lista, buscas, mercado, comparar, admin
├── tests/
│   ├── unit/                   # normalização, geografia, validação, parsers, deduplicação
│   ├── integration/            # pipeline completo, upsert, ciclo de vida, migração de base legada
│   └── fixtures/               # HTML de exemplo
├── deploy/
│   ├── systemd/                # serviços e timers
│   └── nginx/                  # referência de proxy reverso
└── scripts/
    ├── backup.sh               # cópia consistente do SQLite com rotação de 14 dias
    ├── dev.ps1                 # setup e execução local no Windows
    ├── import_and_search_sources.py
    ├── run_batch_collection.py # compatibilidade: chama `radar collect --all`
    └── mass_collect_all.py     # compatibilidade: chama `radar collect --all --limit`
```

---

## Requisitos

- Ubuntu Server 24.04 LTS (ou outra distribuição Linux com systemd)
- Python 3.12 ou superior
- SQLite com suporte a FTS5 (presente nas distribuições atuais)
- Nginx, para publicar o dashboard na rede interna (opcional em desenvolvimento)
- Chromium e Playwright, somente se o modo navegador headless for usado

Recursos de referência usados em produção: 2,5 GB de RAM e 4 núcleos. A coleta é sequencial e cabe nesse ambiente.

---

## Instalação

### Desenvolvimento

```bash
git clone https://github.com/marceloasl99/radar-imoveis.git
cd radar-imoveis
python3.12 -m venv venv
venv/bin/pip install -e ".[dev]"
cp .env.example .env          # ajuste RADAR_DB_PATH para um caminho local
venv/bin/radar db init        # cria o esquema em um banco novo
venv/bin/pytest               # executa a suíte de testes
```

### Produção

Os diretórios seguem o padrão do README de implantação:

| Diretório | Conteúdo |
|---|---|
| `/opt/radar-imobiliario/app` | Código-fonte (cópia do repositório) |
| `/opt/radar-imobiliario/venv` | Ambiente virtual Python |
| `/var/lib/radar-imobiliario/` | Banco SQLite e arquivos WAL |
| `/etc/radar-imobiliario/.env` | Configuração com permissões restritas |
| `/var/backups/radar-imobiliario/` | Backups do banco |

Após copiar o código para `/opt/radar-imobiliario/app`:

```bash
/opt/radar-imobiliario/venv/bin/pip install -e /opt/radar-imobiliario/app
sudo cp deploy/systemd/*.service deploy/systemd/*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now radar-dashboard radar-collect.timer radar-collect-weekly.timer
```

---

## Configuração

Todas as variáveis usam o prefixo `RADAR_` e podem ser definidas no arquivo `.env` (ou apontado por `RADAR_ENV_FILE`).

| Variável | Padrão | Descrição |
|---|---|---|
| `RADAR_DB_PATH` | `/var/lib/radar-imobiliario/radar.db` | Caminho do banco SQLite |
| `RADAR_LOG_LEVEL` | `INFO` | Nível de log |
| `RADAR_STREAMLIT_HOST` | `127.0.0.1` | Endereço do Streamlit (nunca exponha a porta 8501) |
| `RADAR_STREAMLIT_PORT` | `8501` | Porta do Streamlit |
| `RADAR_BASE_URL_PATH` | `/radar` | Prefixo de URL atrás do Nginx |
| `RADAR_COLLECT_DELAY_SECONDS` | `2.0` | Atraso padrão entre requisições |
| `RADAR_USER_AGENT` | `RadarImobiliario/1.0 (+http://10.0.0.120/radar; coleta local; contato tecnico)` | Identificação honesta do coletor |
| `RADAR_HTTP_TIMEOUT_SECONDS` | `20` | Timeout de cada requisição |
| `RADAR_MAX_PAGES_PER_QUERY` | `60` | Páginas por consulta (sobrescrito por fonte em `max_pages`) |
| `RADAR_MAX_ITEMS_PER_SOURCE` | `20000` | Teto de anúncios válidos por fonte em cada execução |
| `RADAR_ENRICH_LIMIT_PER_RUN` | `150` | Páginas de detalhe visitadas por execução de enriquecimento |
| `RADAR_COMMIT_BATCH_SIZE` | `200` | Tamanho do lote de gravação |
| `RADAR_MISSED_RUNS_POSSIBLY_INACTIVE` | `2` | Coletas saudáveis sem ver o anúncio antes de `possibly_inactive` |
| `RADAR_MISSED_RUNS_INACTIVE` | `3` | Coletas saudáveis sem ver o anúncio antes de `inactive` |

> **Atenção:** o campo `max_pages` de cada fonte, quando preenchido, tem prioridade sobre `RADAR_MAX_PAGES_PER_QUERY`. A Chaves na Mão está configurada com 300 páginas por rota e a Lopes com 20.

---

## Uso da linha de comando

Todos os comandos são executados com `radar` (ou `venv/bin/radar` no servidor).

### Banco de dados

| Comando | Descrição |
|---|---|
| `radar db init` | Cria o esquema em um banco novo (desenvolvimento e testes) |
| `radar db upgrade` | Aplica as migrações pendentes (uso em produção) |

### Fontes

| Comando | Descrição |
|---|---|
| `radar sources list` | Lista fontes com status, saúde e último rendimento |
| `radar sources add --name N --domain D --type T` | Cadastra fonte em `pending_review` |
| `radar sources approve --id ID --notes "..."` | Aprova a fonte após revisão de termos |
| `radar sources pause --id ID` | Pausa a fonte |

Tipos de conector: `lopes`, `chavesnamao`, `http_html` (genérico), `browser` e `fixture`.

### Coleta

| Comando | Descrição |
|---|---|
| `radar collect --all` | Coleta todas as fontes aprovadas, mais produtivas primeiro, e executa a pós-coleta |
| `radar collect --all --skip-empty 3` | Pula fontes com 3 ou mais execuções vazias seguidas |
| `radar collect --all --skip-recent-hours 12` | Pula fontes coletadas com sucesso nas últimas 12 horas |
| `radar collect --all --limit 10` | Limita a quantidade de fontes |
| `radar collect --source ID --max-pages 5` | Coleta uma fonte com limite de páginas |
| `radar collect --source ID --dry-run` | Executa sem gravar no banco |
| `radar collect --no-post` | Não executa a pontuação e a limpeza ao final |

### Enriquecimento e manutenção

| Comando | Descrição |
|---|---|
| `radar enrich [--limit N] [--source ID]` | Visita páginas de detalhe dos anúncios menos completos |
| `radar maintain --renormalize` | Reaplica normalização, tipo, título e qualidade a toda a base |
| `radar maintain --dedup` | Procura duplicatas entre fontes em toda a base |
| `radar maintain --score` | Recalcula o score de oportunidade |
| `radar maintain --all` | Executa as três rotinas acima |

### Diagnóstico

| Comando | Descrição |
|---|---|
| `radar runs --limit 20` | Lista as execuções recentes com achados, novos e inativados |
| `radar healthcheck` | Mostra contagens, alertas de qualidade e o caminho do banco |
| `radar alerts run` | Gera alertas dentro do app (novos em buscas salvas, quedas de preço, inativação) |
| `radar demo [--n 600]` | Cria um banco com anúncios fictícios para testar o app sem coletar |
| `radar dashboard [--port 8501]` | Inicia o painel web (Streamlit) |

No Windows, você também pode usar `.\scripts\dev.ps1 -Demo` para criar o ambiente virtual, aplicar migrações, gerar os dados de demonstração e abrir o dashboard.

---

## Dashboard

Acesso em `http://<servidor>/radar/` (ou `http://localhost:8501` em desenvolvimento). O painel usa menu superior fixo (`st.navigation`) e filtros recolhíveis na barra lateral.

| Menu | Conteúdo |
|---|---|
| **🏠 Explorar** | Tabela paginada com filtros laterais (múltiplos bairros, grupo Studio/Kitnet no SQL, atalhos prontos, chips removíveis), escolha de colunas, salvar busca, exportação CSV e abertura da **Ficha do imóvel** |
| **🗺️ Mapa** | Mapa interativo (`streamlit-folium`) onde você desenha **retângulo, polígono ou círculo** para selecionar imóveis; permite salvar regiões reutilizáveis no Explorar, nas Buscas e no Mercado |
| **⭐ Minha Lista** | Imóveis marcados organizados por etapa (*Interessado*, *Visitar*, *Visitado*, *Proposta*, *Descartado*), com nota, etiquetas, variação de preço desde a marcação e exportação CSV |
| **🔔 Buscas e Alertas** | Caixa de notificações dentro do app (com contador no menu), buscas salvas com contagem de novos imóveis e gestão de regiões salvas |
| **📊 Mercado** | Indicadores gerais, mediana de preço/m² por bairro (intervalo P25–P75), ranking dos bairros mais baratos e caros, distribuição e evolução semanal (com filtro opcional por região salva) |
| **⚖️ Comparar** | Comparação lado a lado de 2 a 4 imóveis com destaque verde para o melhor valor de cada linha |
| **⚙️ Administração** | Gestão de fontes (aprovar, pausar, coletar, cadastrar), execuções com atualização automática, alertas de qualidade, duplicatas, importação manual CSV/Excel e manutenção em segundo plano |

A **Ficha do imóvel** (diálogo) exibe métricas completas, gráfico de histórico de preço, alertas de qualidade explicados, mini-mapa (exato ou aproximado pelo centro do bairro), duplicatas em outras fontes, imóveis semelhantes e controles da Minha Lista.

---

## Fontes e políticas de conformidade

### Estados de uma fonte

| Estado | Coletável | Quando é usado |
|---|---|---|
| `pending_review` | Não | Toda fonte nova, até revisão de termos |
| `approved` | Sim | Fonte revisada e liberada |
| `paused` | Não | Pausa manual, ou limite de taxa (HTTP 429) |
| `blocked_by_policy` | Não | Bloqueio HTTP 403 ou violação de política |
| `broken` | Não | Marcada manualmente quando o acesso deixa de funcionar |

### Saúde da coleta

| Saúde | Significado |
|---|---|
| `ok` | A última execução rendeu anúncios válidos |
| `low` | O rendimento caiu mais de 50% em relação à média das execuções anteriores |
| `empty` | A execução roda, mas não extrai nada (rota ou parser provavelmente mudou) |
| `error` | A última execução falhou |
| `unknown` | Fonte ainda não coletada |

### Regras obrigatórias

- Nenhuma fonte `pending_review` ou `blocked_by_policy` é coletada.
- Respostas **403** bloqueiam a fonte. Respostas **429** pausam a fonte. Em nenhum caso há tentativa de contornar a proteção.
- O coletor se identifica com `RADAR_USER_AGENT`, respeita `robots.txt` como verificação operacional e aplica atraso por fonte.
- Não são armazenadas fotografias, nem telefones ou e-mails de anunciantes.
- Grandes portais (ZAP, OLX, QuintoAndar, Imovelweb, RE/MAX, EmCasa) permanecem em `pending_review` até que os termos de uso sejam revisados e o acesso esteja documentado como autorizado.

### Ordem de preferência para obter dados

1. API oficial ou feed autorizado
2. Exportação ou integração disponibilizada pela própria fonte
3. Integração autorizada por escrito
4. Coleta HTML compatível com os termos
5. Importação manual (CSV, Excel ou JSON)

---

## Modelo de dados

### Tabelas

| Tabela | Descrição |
|---|---|
| `sources` | Fontes, status de conformidade, saúde, rendimento e limites |
| `search_profiles` | Pesquisas configuradas (reservado para agendamento por perfil) |
| `collection_runs` | Histórico de execuções: páginas, achados, novos, atualizados, rejeitados, inativados, erros |
| `listings` | Anúncios, com valores, características, localização, qualidade e score |
| `listing_snapshots` | Histórico de alterações de preço e de criação |
| `duplicate_candidates` | Pares de anúncios de fontes diferentes com confiança e motivo |
| `listings_fts` | Índice FTS5 (título, endereço, bairro, rua, código, descrição) mantido por gatilhos |

### Campos principais de `listings`

| Grupo | Campos |
|---|---|
| Identificação | `source_id`, `external_id`, `canonical_url`, `title` |
| Operação | `operation` (`sale` ou `rent`), `property_type` |
| Valores (em centavos) | `price`, `rent_price`, `condo_fee`, `property_tax`, `price_per_m2` |
| Características | `area_useful_m2`, `area_total_m2`, `bedrooms`, `suites`, `bathrooms`, `parking_spaces` |
| Localização | `city`, `neighborhood`, `neighborhood_raw`, `street`, `address_public`, `latitude`, `longitude` |
| Ciclo de vida | `status`, `missed_runs`, `first_seen_at`, `last_seen_at`, `published_at`, `enriched_at` |
| Qualidade | `data_completeness`, `quality_flags` (JSON), `quality_score` |
| Análise | `opportunity_score`, `price_vs_median_pct`, `seen_in_sources` |

Os valores monetários são armazenados em **centavos inteiros** para evitar erros de arredondamento.

---

## Regras de normalização e qualidade

| Regra | Detalhe |
|---|---|
| Preços | Convertidos para centavos. Reconhece `R$ 520.000`, `R$ 2.500/mês`, `500 mil`, `1,2 milhão` |
| Área | Metros quadrados. Útil e total são campos separados |
| Campo desconhecido | Sempre `NULL`, nunca zero ou valor padrão |
| Quartos e vagas | Em faixa ("1 a 2"), usa o menor valor |
| Bairro | Comparado a lista canônica de distritos e bairros de SP, com aliases e fuzzy match. Se o texto for rua, vai para `street` |
| Cidade | Padrão São Paulo. Outra cidade informada pela fonte é mantida e recebe o alerta `fora_de_sao_paulo` |
| Tipo | Inferido do título, da URL e do rótulo da fonte: apartamento, casa, sobrado, cobertura, studio, kitnet, flat, galpão, sala, loja, terreno, prédio, chácara, comercial |
| Título | Quando a fonte envia texto genérico ("Cód:", "8", código isolado), gera-se `Apartamento 2 quartos, 65 m², Pinheiros à venda` |
| URL | Remove parâmetros de rastreamento (`utm_*`, `gclid`, `fbclid`) e barra final |
| Preço/m² | Calculado apenas com preço e área válidos |
| Datas | UTC no banco. Data de publicação só quando a fonte a informa |

### Alertas de qualidade (`quality_flags`)

| Alerta | Significado | Peso na nota |
|---|---|---|
| `sem_preco` | Nenhum preço informado | Alto |
| `preco_fora_faixa` | Venda fora de R$ 30 mil a R$ 200 milhões | Alto |
| `aluguel_fora_faixa` | Aluguel fora de R$ 300 a R$ 500 mil por mês | Alto |
| `preco_m2_implausivel` | Preço/m² fora da faixa de SP (venda: R$ 800 a R$ 80 mil) | Alto |
| `sem_area` | Área não informada | Médio |
| `area_fora_faixa` | Área menor que 8 m² ou maior que 50 mil m² | Médio |
| `sem_bairro` | Bairro desconhecido | Médio |
| `sem_quartos` | Quartos não informados | Baixo |
| `quartos_implausivel` | Mais de 15 quartos | Baixo |
| `fora_de_sao_paulo` | Cidade diferente da capital | Alto |
| `tipo_desconhecido` | Tipo fora da lista conhecida | Baixo |
| `titulo_fraco` | Título genérico ou muito curto | Mínimo |

A **nota de qualidade** (0 a 1) combina 60% de ausência de alertas com 40% da completude do registro.

---

## Score de oportunidade

O score vai de 0 a 100 e é calculado para cada anúncio ativo:

| Componente | Pontos | Regra |
|---|---|---|
| Desconto frente à mediana | até 60 | Preço/m² comparado à mediana do mesmo bairro, operação e tipo. Zero pontos quando o imóvel está 20% acima da mediana. Desconto acima de 55% é reduzido pela metade, pois costuma indicar erro de dado |
| Qualidade | até 20 | Nota de qualidade multiplicada por 20 |
| Frescor | 10, 6 ou 2 | Anúncio com até 7 dias, até 30 dias ou mais antigo |
| Quedas de preço | até 10 | 5 pontos por alteração de preço registrada |

A mediana só é usada quando o grupo tem pelo menos 5 anúncios com qualidade igual ou superior a 0,5. Sem amostra suficiente, o score fica vazio. Como a base de um bairro pode ser pequena, o score deve ser lido junto com a quantidade de anúncios do grupo.

---

## Ciclo de vida dos anúncios

A cada coleta bem-sucedida de uma fonte, os anúncios dessa fonte que **não** apareceram são contados como faltantes:

```
active ──(2 faltas)──► possibly_inactive ──(3 faltas)──► inactive
   ▲                                                         │
   └────────────────(reaparece na fonte)─────────────────────┘
```

Regras de proteção:

- Uma coleta **sem itens válidos** ou **com erro HTTP** não conta como saudável e não inativa nada.
- Um anúncio que reaparece zera o contador e volta a `active`.
- Enriquecimento que retorna 404 também soma uma falta.

---

## Deduplicação entre fontes

Dois anúncios de **fontes diferentes** são candidatos ao mesmo imóvel quando compartilham a operação e pontuam pelo menos 0,70:

| Critério | Pontos |
|---|---|
| Mesmo bairro | 0,25 |
| Mesma rua | 0,20 |
| Área útil com diferença de até 3% | 0,25 (até 10%: 0,10) |
| Mesmo número de quartos | 0,10 |
| Mesmo número de vagas | 0,05 |
| Preço com diferença de até 3% | 0,20 (até 8%: 0,10) |
| Mesmo tipo | 0,05 |

Os pares ficam em `duplicate_candidates`. **Nada é fundido automaticamente**: a página Duplicatas mostra os pares para comparação de preço entre anunciantes, e a coluna `Fontes` indica quantas fontes anunciam o mesmo imóvel.

---

## Implantação em produção

### Serviços e timers

| Unidade | Gatilho | Função |
|---|---|---|
| `radar-dashboard.service` | Permanente | Streamlit em `127.0.0.1:8501`, reinicia em falha |
| `radar-collect.timer` | 06h, 13h e 20h | Coleta todas as fontes aprovadas e depois enriquece |
| `radar-collect.service` | Pelo timer | `radar collect --all --skip-empty 3` seguido de `radar enrich` |
| `radar-collect-weekly.timer` | Domingo às 02h | Varredura completa, inclusive fontes vazias |
| `radar-collect-weekly.service` | Pelo timer | `radar collect --all` seguido de `radar maintain --all` |

### Nginx

O Nginx publica o dashboard na porta 80 apenas para a rede interna ou VPN. A referência está em `deploy/nginx/radar-nginx.conf`. Antes de qualquer recarga:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

### Checklist de regras de rede

1. O Streamlit escuta somente em `127.0.0.1:8501`.
2. A porta 80 não é exposta à internet pública.
3. O firewall permite a porta 80 somente pela VPN.
4. Nenhum serviço da aplicação roda como `root`.

---

## Operação e monitoramento

### Comandos úteis no servidor

```bash
systemctl status radar-dashboard radar-collect.timer radar-collect-weekly.timer
systemctl list-timers | grep radar
journalctl -u radar-collect -n 200 --no-pager
journalctl -u radar-dashboard -f
radar-cli() { sudo -u radar env RADAR_ENV_FILE=/etc/radar-imobiliario/.env PYTHONPATH=/opt/radar-imobiliario/app/src /opt/radar-imobiliario/venv/bin/radar "$@"; }
radar-cli healthcheck
radar-cli runs --limit 30
```

### Sinais de alerta

| Sinal | Ação sugerida |
|---|---|
| Fonte `empty` por três rodadas seguidas | Verificar se a rota ou o layout mudou e ajustar o conector |
| Fonte `low` | Verificar mudança de layout ou bloqueio parcial |
| Fonte `error` | Ler o erro em "Fontes e Execuções" |
| Fonte `paused` com erro 429 | Aguardar e, se necessário, reaprovar após revisão |
| Fonte `blocked_by_policy` | Não tentar contornar; revisar a permissão da fonte |
| Muitos alertas `preco_m2_implausivel` | Revisar o normalizador de preço da fonte |

---

## Backup e restauração

O script `scripts/backup.sh` cria uma cópia consistente com `sqlite3 .backup`, aplica permissões restritas e mantém os últimos 14 dias:

```bash
sudo bash scripts/backup.sh
```

> **Não copie o arquivo `.db` diretamente** enquanto houver escrita ativa com WAL. Use sempre o comando `.backup`.

Para restaurar:

```bash
sudo systemctl stop radar-dashboard
sudo cp /var/backups/radar-imobiliario/radar_AAAAMMDD_HHMMSS.db /var/lib/radar-imobiliario/radar.db
sudo chown radar:radar /var/lib/radar-imobiliario/radar.db
sudo systemctl start radar-dashboard
```

Teste a restauração periodicamente em uma cópia, sem tocar na base em uso.

---

## Testes e qualidade de código

```bash
venv/bin/pytest                # 36 testes unitários e de integração
venv/bin/ruff check src tests  # estilo e erros comuns
```

| Arquivo de teste | Cobre |
|---|---|
| `tests/unit/test_normalization.py` | Preços, áreas, inteiros, preço/m², completude |
| `tests/unit/test_geo_and_quality.py` | Bairros, separação rua/bairro, tipo, títulos, validação, cidade |
| `tests/unit/test_collector_parsers.py` | Parsers da Lopes, da Chaves na Mão, JSON-LD e URLs de anúncio |
| `tests/unit/test_deduplication.py` | Pontuação de pares entre fontes |
| `tests/unit/test_policies.py` | Estados de conformidade das fontes |
| `tests/unit/test_geo_regions.py` | Polígonos, círculos, furos, bbox, centroides e regra exata vs. aproximada |
| `tests/unit/test_filters.py` | Normalização, chips e conversão de filtros (incluindo grupo Studio/Kitnet e atalhos) |
| `tests/integration/test_db_and_collection.py` | Pipeline completo, upsert por código externo, histórico de preço, ciclo de vida e migração de base legada |
| `tests/integration/test_alerts_and_import.py` | Marcações, regiões, buscas salvas, alertas no app, importação CSV e carga de demonstração |
| `tests/integration/test_dashboard_smoke.py` | Testes de fumaça das páginas do dashboard via `streamlit.testing.v1.AppTest` |

Os testes usam bancos temporários e não dependem de rede.

---

## Migrações do banco

O esquema é versionado com Alembic. O comando `radar db upgrade` é idempotente e carimba bancos anteriores à versão 2.0 antes de aplicar as migrações.

| Revisão | Conteúdo |
|---|---|
| `0001_baseline` | Esquema original (v1.0) |
| `0002_quality_scale` | Novas colunas, `duplicate_candidates`, índices compostos, FTS5 com gatilhos e limpeza de dados legados (duplicatas por código, valores padrão inventados, ruas gravadas como bairro) |
| `0003_usability` | Tabelas `listing_marks`, `regions`, `saved_searches`, `notifications` e índice `(latitude, longitude)` |

Para criar uma nova migração:

```bash
venv/bin/alembic revision -m "descricao"
```

---

## Solução de problemas

| Sintoma | Causa provável | Solução |
|---|---|---|
| `database is locked` | Duas escritas simultâneas longas | O timeout de 30 segundos costuma resolver; verifique processos de coleta em andamento |
| Dashboard não atualiza após coleta | Cache de metadados (2 minutos) | Aguarde ou clique em Atualizar |
| Busca livre sem resultado | Termo com caracteres especiais | O sistema faz fallback para busca sem FTS automaticamente |
| `healthcheck` mostra alertas em excesso | Fonte nova com layout diferente | Veja a página Fontes e Execuções, aba de qualidade |
| Coleta trava em uma fonte | Site lento | O timeout por requisição é de 20 segundos; a fonte é registrada como erro e a coleta segue |

---

## Princípios e limites

### Princípios

| Princípio | Descrição |
|---|---|
| Conectores isolados | Cada fonte tem seu adaptador, testes e diagnóstico |
| Dados rastreáveis | Cada anúncio guarda fonte, código externo e momento da observação |
| Histórico em vez de sobrescrita | Mudanças de preço geram snapshots |
| Falhas visíveis | Saúde por fonte e alertas de qualidade na interface |
| Sem invenção de dados | Desconhecido é `NULL` |
| Uso autorizado e responsável | Nenhuma etapa burla controles de acesso |

### Fora do escopo

- Contorno de CAPTCHA, login, paywall ou controles anti-bot
- Proxies residenciais ou técnicas de evasão
- Republicação de fotografias ou cópia integral de conteúdo de portais
- Sistema distribuído de filas, Kubernetes ou microsserviços
- Aplicativo móvel nativo ou modelos de avaliação de imóveis

---

## Roteiro

| Item | Situação |
|---|---|
| Conectores para Lopes e Chaves na Mão | Concluído (v2.0) |
| Coletor genérico por sitemap e JSON-LD | Concluído (v2.0) |
| Qualidade, ciclo de vida, duplicatas e score | Concluído (v2.0) |
| Revisão de termos e aprovação dos grandes portais | Pendente, depende de decisão de negócio |
| Conectores por plataforma (Tecimob, Vista, Jetimob e outras) | Planejado |
| Alertas de queda de preço por e-mail ou Telegram | Planejado |
| Mapa com localização aproximada | Planejado, quando a licença de dados permitir |
| Migração para PostgreSQL | Avaliar se a concorrência ou o volume exigirem |

---

## Histórico de versões

| Versão | Data | Principais mudanças |
|---|---|---|
| 2.1.0 | 26/12/2026 | Menu superior (`st.navigation`), filtros laterais persistentes com múltiplos bairros e correção do filtro Studio/Kitnet no SQL, ficha do imóvel com histórico e mini-mapa, página **Mapa** com desenho de área e regiões salvas, **Minha Lista** por etapas, **Buscas salvas e alertas** dentro do app, **Comparar**, **Mercado** com evolução semanal e filtro por região, **Administração** com gestão de fontes, auto-refresh, importação CSV/Excel e manutenção, CLI `radar demo` / `radar dashboard` / `radar alerts run`, `scripts/dev.ps1` e proteção XSRF reativada |
| 2.0.0 | 30/10/2026 | Migrações Alembic, paginação real da Lopes e da Chaves na Mão, coletor genérico por sitemap, validação e nota de qualidade, bairros canônicos, ciclo de vida, duplicatas entre fontes, score de oportunidade, FTS5, dashboard paginado e coleta em segundo plano |
| 1.0.0 | 28/10/2026 | Primeira versão: coleta básica, dashboard com filtros, persistência em SQLite, implantação com systemd e Nginx |

O plano original de implantação da versão 1.0 foi substituído por esta documentação.
