from ..models.listing import Listing


def find_possible_duplicates(target: Listing, candidates: list[Listing]) -> list[tuple[Listing, float]]:
    """
    Identifica possíveis duplicatas entre anúncios de fontes diferentes.
    Retorna lista de (Listing, confiança de 0.0 a 1.0).
    Critérios: mesmo bairro, mesma área útil (+- 5%), mesmos quartos, preço similar (+- 10%).
    """
    duplicates = []
    for cand in candidates:
        if cand.id == target.id or cand.source_id == target.source_id:
            continue

        score = 0.0
        # Mesmo bairro
        if target.neighborhood and cand.neighborhood:
            if target.neighborhood.strip().lower() == cand.neighborhood.strip().lower():
                score += 0.35

        # Área útil similar (+- 5%)
        if target.area_useful_m2 and cand.area_useful_m2:
            diff_area = abs(target.area_useful_m2 - cand.area_useful_m2) / target.area_useful_m2
            if diff_area <= 0.05:
                score += 0.30
            elif diff_area <= 0.15:
                score += 0.15

        # Quartos iguais
        if target.bedrooms is not None and cand.bedrooms is not None:
            if target.bedrooms == cand.bedrooms:
                score += 0.15

        # Preço próximo (+- 10%)
        if target.price and cand.price:
            diff_price = abs(target.price - cand.price) / target.price
            if diff_price <= 0.10:
                score += 0.20

        if score >= 0.70:
            duplicates.append((cand, round(score, 2)))

    return sorted(duplicates, key=lambda x: x[1], reverse=True)
