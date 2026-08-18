"""Tashkent city district (TET) definitions for HET billing."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class District:
    """One Tashkent district enterprise in the billing system."""

    code: str
    name: str

    @property
    def slug(self) -> str:
        """Filesystem-safe folder name, e.g. 26262_UCHTEPA_TET."""
        safe_name = self.name.strip().strip('"').replace(" ", "_").upper()
        return f"{self.code}_{safe_name}"


# All 12 Tashkent city districts visible in the enterprise picker.
TASHKENT_DISTRICTS: tuple[District, ...] = (
    District("26262", "UCHTEPA TET"),
    District("26264", "BEKTEMIR TET"),
    District("26266", "YUNUSOBOD TET"),
    District("26269", "MIRZO ULUGBEK TET"),
    District("26273", "MIROBOD TET"),
    District("26277", "SHAYHONTOHUR TET"),
    District("26280", "OLMAZOR TET"),
    District("26283", "SERGELI TET"),
    District("26287", "YAKKASAROY TET"),
    District("26290", "YASHNOBOD TET"),
    District("26292", "YANGI HAYOT TET"),
    District("26294", "CHILONZOR TET"),
)


def get_district(code: str) -> District | None:
    for district in TASHKENT_DISTRICTS:
        if district.code == code:
            return district
    return None
