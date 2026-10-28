import re
import sys
from urllib.parse import urlparse
from radar.db.engine import get_session
from radar.db.repositories import SourceRepository, ListingRepository, CollectionRunRepository
from radar.models.source import Source, SourceStatus
from radar.models.collection_run import RunStatus
from radar.domain.policies import can_collect
from radar.domain.normalization import (
    parse_brl_price,
    parse_area_m2,
    parse_integer,
    compute_price_per_m2,
    compute_completeness,
    compute_content_hash,
)
import httpx
from bs4 import BeautifulSoup

RAW_TEXT = """
1. Lopes – lopes.com.br
2. Coelho da Fonseca – coelhodafonseca.com.br
3. Brasil Brokers – brasilbrokers.com.br
4. Auxiliadora Predial – auxiliadorapredial.com.br
5. RE/MAX – remax.com.br
6. Cyrela – cyrela.com.br
7. Cury – cury.com.br
8. Plano&Plano – planoeplano.com.br
9. Even – even.com.br
10. Helbor – helbor.com.br
11. EZTEC – eztec.com.br
12. Tecnisa – tecnisa.com.br
13. Gafisa – gafisa.com.br
14. MRV – mrv.com.br
15. Vivenda – vivenda.com.br
16. Direcional – direcional.com.br
17. Pacaembu – pacaembu.com.br
18. Iguatemi – iguatemi.com.br
19. São Carlos – scsa.com.br
20. BR7 – br7.com.br
21. Lyon Capital – lyoncapital.com.br
22. Terra Nova – dcterranova.com
23. GWI – gwirealestate.com.br
24. Helena Mendes – helenamendes.com.br
25. Foxter Cia Imobiliária – foxterciaimobiliaria.com.br
26. Póvoa Boutique Imobiliária – povoaimoveis.com.br
27. Gransul Imóveis – gransulimoveis.com.br
28. Imobiliária Sol Nascente – (sem site próprio divulgado)
29. Nova São Paulo – (sem site próprio divulgado)
30. Terrara Imóveis – terrarainterlagos.com.br
31. Plen Imobiliária – plenimobiliaria.com.br
32. Sabel Imóveis – sabelimoveis.com.br
33. Guapira Imóveis – guapiraimoveis.com.br
34. Sagres Imóveis – sagresimoveis.com.br
35. Nilde Imóveis – nildeimoveis.com.br
36. Bons Dias Imobiliária – bonsdias.com.br
37. Imobiliária 3 de Ouro – imobiliaria3deouro.com.br
38. Lourenço & Dias – lourencoedias.com.br
39. Leardi Imóveis – leardi.com.br
40. Ymove – ymove.com.br
41. YK Private Imóvel – ykprivateimovel.com
42. Sellar Imóveis – sellarimoveis.com.br
43. Oliver Marques – olivermarques.com.br
44. Roque Farias Consultoria – (sem site próprio divulgado)
45. Caramelo Imóveis – carameloimoveis.com.br
46. S2brokers Real Estate – s2brokers.com.br
47. Imobiliária Esteves – imobiliariaesteves.com.br
48. Despertar Imóveis – (sem site próprio divulgado)
49. Simonetti Negócios Imobiliários – (sem site próprio divulgado)
50. CRS Administração de Imóveis – crsadmimoveis.com.br
51. ADMA Imóveis – (sem site próprio divulgado)
52. NSK3 Imóveis – (sem site próprio divulgado)
53. Marcos Pimenta Imóveis – (sem site próprio divulgado)
54. Tânia Amorim Consultoria – (sem site próprio divulgado)
55. Medeiros Consultoria – (sem site próprio divulgado)
56. RIZK Imóveis – (sem site próprio divulgado)
57. EmCasa Imóveis – emcasa.com.br
58. Casaviva Incorporadora – (sem site próprio divulgado)
59. Cushman & Wakefield – cushmanwakefield.com.br
60. Etic Imóveis – eticimoveis.com.br
192. Home New SP – homenewsp.com
193. CapitalHome Imóveis – capitalhome.com.br
194. Quadra Realty – quadrarealty.com.br
195. Vendcom Imóveis – vendcomimoveis.com.br
196. Zl Imóvel – zlimovel.com.br
197. ZN Imóvel – znimovel.com.br
198. ZO Imóvel – zoimovel.com.br
199. ZS Imóvel – zsimovel.com.br
200. Imovelweb – imovelweb.com.br
Abyara – abyara.com.br
Karisma Imóveis – karismaimoveis.com.br
VM Mais Imóveis – vmmais.net.br
Bamberg Imóveis – bamberg.com.br
Portioli Reis – portiolireis.com.br
Fernandez Mera – fernandezmera.com.br
Spina Imóveis – spinaimoveis.com.br
Graiche Imóveis – graiche.com.br
Rutter Negócios Imobiliários – rutter.com.br
Prime Flats – primeflats.com.br
Baroni Imóveis – baroniimoveis.com.br
Mirantte – mirantte.com.br
"""

def normalize_domain(d: str) -> str:
    d = d.lower().strip()
    d = re.sub(r"^https?://", "", d)
    d = re.sub(r"^www\.", "", d)
    d = d.split("/")[0]
    return d

def parse_items(text: str):
    items = []
    lines = text.strip().split("\n")
    for line in lines:
        line = line.strip()
        if not line or "sem site" in line.lower():
            continue
        # Pattern "1. Lopes – lopes.com.br" ou "Nome – site"
        m = re.search(r"^(?:\d+\.\s*)?([^\–\-]+)[\–\-]\s*([a-zA-Z0-9\.\-]+)", line)
        if m:
            name = m.group(1).strip()
            # Remove asteriscos
            name = name.replace("*", "").strip()
            domain = normalize_domain(m.group(2))
            if "." in domain and not domain.endswith("."):
                items.append((name, domain))
    return items

def main():
    session = get_session()
    source_repo = SourceRepository(session)
    existing_sources = source_repo.list_all()

    existing_domains = {normalize_domain(s.domain): s for s in existing_sources}
    existing_names = {s.name.lower().strip(): s for s in existing_sources}

    raw_items = parse_items(RAW_TEXT)
    print(f"Total bruto de entradas extraídas: {len(raw_items)}")

    unique_new = {}
    duplicates_count = 0

    for name, domain in raw_items:
        if domain in existing_domains:
            duplicates_count += 1
            continue
        if name.lower() in existing_names:
            duplicates_count += 1
            continue
        if domain in unique_new:
            duplicates_count += 1
            continue
        unique_new[domain] = name

    print(f"Duplicados ignorados: {duplicates_count}")
    print(f"Novas imobiliárias únicas a cadastrar: {len(unique_new)}")

    added_sources = []
    for domain, name in unique_new.items():
        # Portais maiores com termos restritos iniciam como pending_review
        status = SourceStatus.APPROVED
        if domain in ("imovelweb.com.br", "remax.com.br", "emcasa.com.br"):
            status = SourceStatus.PENDING_REVIEW

        src = source_repo.create(
            name=name,
            domain=domain,
            connector_type="http_html",
            status=status,
            terms_url=f"https://www.{domain}",
            permission_notes="Pesquisa e catálogo de imóveis em São Paulo, SP",
        )
        added_sources.append(src)

    print(f"✓ {len(added_sources)} novas imobiliárias adicionadas com sucesso ao banco!")

if __name__ == "__main__":
    main()
