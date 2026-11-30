from akilli_tarti.domain.enums import Gender

_GENDER_OFFSET = {Gender.MALE: 5, Gender.FEMALE: -161}


def basal_metabolic_rate(weight_kg: float, height_cm: float, age_years: int, gender: Gender) -> int:
    """Mifflin-St Jeor (1990) bazal metabolizma hızı, kcal/gün."""
    return round(10 * weight_kg + 6.25 * height_cm - 5 * age_years + _GENDER_OFFSET[gender])
