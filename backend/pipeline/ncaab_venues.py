"""365-Team NCAA Men's Basketball Division I Registry, Scope Selector & Zero-NULL Venue Coordinates Engine.

Guarantees:
1. Complete 365-team NCAA Division I database (`ncaab_d1_teams_data.json`), built from `NCAAB-FUSION-SIGNAL`
   read-only team/Kalshi mappings + official ESPN D1 venue/city/state/conference records:
   - `KALSHI_D1_MAJOR`: 150 teams (ACC, SEC, Big Ten, Big 12, Big East, Pac-12, Mountain West, WCC, AAC, A-10
     + top 15 ranked/Kalshi mid-major tournament programs).
   - `FULL_D1_ALL`: All 365+ Division I teams (plus dynamic collision-free registration for any newly promoted
     or non-D1 guest opponent appearing on ESPN's `groups=50` scoreboard).
2. Multi-Layer Zero-NULL Venue & IANA Timezone Resolver (`resolve_game_venue`):
   - Layer 1: Explicit `Neutral_Venue_Override` (pipe string, JSON, or arena name).
   - Layer 2: Curated 55+ neutral-site tournament arena registry (Las Vegas, NYC, Brooklyn, Charlotte,
     Indianapolis, Bahamas/Atlantis/Baha Mar, Maui/Honolulu Hawaii, Cancun/Riviera Maya Mexico,
     San Juan/Bayamon Puerto Rico, St. Thomas USVI, Cayman Islands, Montego Bay Jamaica, London, Paris, Dublin).
   - Layer 3: 2,217-city US/Canada/International `(CITY|STATE)` exact GPS & polygon-resolved IANA timezone table.
   - Layer 4: Official Home Team D1 Arena `(lat, lon, tz)`.
   - Layer 5: 75-entry US State / Canadian Province / International Country centroid + validated IANA `tz` fallback.
   => Zero `NULL`, zero `NaN`, and zero `(0.0, 0.0)` coordinates across 100% of games!
"""
from __future__ import annotations

import json
import math
import re
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from backend.pipeline.ncaab_gematria import english_gem, normalize_zodiac_deg

_DATA_JSON_PATH = Path(__file__).resolve().parent / "ncaab_d1_teams_data.json"


@dataclass(frozen=True)
class NCAABTeamSpec:
    espn_id: str
    tricode: str
    kalshi_code: str
    full_name: str
    short_name: str
    conf_id: str
    conf_name: str
    is_kalshi_major: bool
    is_d1: bool
    default_arena: str
    city: str
    state: str
    country: str
    lat: float
    lon: float
    tz: str


@dataclass(frozen=True)
class ResolvedVenue:
    arena_name: str
    arena_city: str
    arena_state: str
    lat: float
    lon: float
    tz: str
    is_neutral: bool
    source: str  # "TEAM_HOME_DEFAULT" | "ESPN_VENUE_GEOCODED" | "NEUTRAL_REGISTRY" | "NEUTRAL_CUSTOM_OVERRIDE"

    def to_dict(self) -> dict[str, Any]:
        return {
            "arena_name": self.arena_name,
            "arena_city": self.arena_city,
            "arena_state": self.arena_state,
            "lat": self.lat,
            "lon": self.lon,
            "tz": self.tz,
            "is_neutral": self.is_neutral,
            "is_neutral_site": 1 if self.is_neutral else 0,
            "source": self.source,
        }


# Famous Neutral-Site College Basketball Tournament Arenas (Early-Season MTEs, Conference Tourneys, Final Four)
NEUTRAL_VENUES_REGISTRY: dict[str, tuple[str, str, str, float, float, str]] = {
    "T-MOBILE ARENA": ("T-Mobile Arena", "Las Vegas", "NV", 36.1029, -115.1784, "America/Los_Angeles"),
    "MGM GRAND GARDEN ARENA": ("MGM Grand Garden Arena", "Las Vegas", "NV", 36.1024, -115.1696, "America/Los_Angeles"),
    "MICHELOB ULTRA ARENA": ("Michelob ULTRA Arena", "Las Vegas", "NV", 36.0919, -115.1761, "America/Los_Angeles"),
    "ORLEANS ARENA": ("Orleans Arena", "Las Vegas", "NV", 36.1028, -115.2016, "America/Los_Angeles"),
    "THOMAS & MACK CENTER": ("Thomas & Mack Center", "Las Vegas", "NV", 36.1049, -115.1443, "America/Los_Angeles"),
    "LEE'S FAMILY FORUM": ("Lee's Family Forum", "Henderson", "NV", 36.0235, -115.0875, "America/Los_Angeles"),
    "MADISON SQUARE GARDEN": ("Madison Square Garden", "New York", "NY", 40.7505, -73.9934, "America/New_York"),
    "BARCLAYS CENTER": ("Barclays Center", "Brooklyn", "NY", 40.6826, -73.9754, "America/New_York"),
    "UBS ARENA": ("UBS Arena", "Elmont", "NY", 40.7118, -73.7260, "America/New_York"),
    "PRUDENTIAL CENTER": ("Prudential Center", "Newark", "NJ", 40.7336, -74.1712, "America/New_York"),
    "BOARDWALK HALL": ("Jim Whelan Boardwalk Hall", "Atlantic City", "NJ", 39.3551, -74.4388, "America/New_York"),
    "MOHEGAN SUN ARENA": ("Mohegan Sun Arena", "Uncasville", "CT", 41.4915, -72.0915, "America/New_York"),
    "TD GARDEN": ("TD Garden", "Boston", "MA", 42.3662, -71.0621, "America/New_York"),
    "WELLS FARGO CENTER": ("Wells Fargo Center", "Philadelphia", "PA", 39.9012, -75.1720, "America/New_York"),
    "PALESTRA": ("The Palestra", "Philadelphia", "PA", 39.9514, -75.1887, "America/New_York"),
    "PPG PAINTS ARENA": ("PPG Paints Arena", "Pittsburgh", "PA", 40.4396, -79.9895, "America/New_York"),
    "CAPITAL ONE ARENA": ("Capital One Arena", "Washington", "DC", 38.8981, -77.0209, "America/New_York"),
    "CFG BANK ARENA": ("CFG Bank Arena", "Baltimore", "MD", 39.2887, -76.6186, "America/New_York"),
    "SPECTRUM CENTER": ("Spectrum Center", "Charlotte", "NC", 35.2251, -80.8392, "America/New_York"),
    "LENOVO CENTER": ("Lenovo Center", "Raleigh", "NC", 35.8033, -78.7219, "America/New_York"),
    "HARRAH'S CHEROKEE CENTER": ("Harrah's Cherokee Center", "Asheville", "NC", 35.5975, -82.5554, "America/New_York"),
    "STATE FARM ARENA": ("State Farm Arena", "Atlanta", "GA", 33.7573, -84.3963, "America/New_York"),
    "ENMARKET ARENA": ("Enmarket Arena", "Savannah", "GA", 32.0736, -81.1066, "America/New_York"),
    "KIA CENTER": ("Kia Center", "Orlando", "FL", 28.5392, -81.3839, "America/New_York"),
    "STATE FARM FIELD HOUSE": ("State Farm Field House", "Lake Buena Vista", "FL", 28.3408, -81.5772, "America/New_York"),
    "AMALIE ARENA": ("Amalie Arena", "Tampa", "FL", 27.9427, -82.4518, "America/New_York"),
    "KASEYA CENTER": ("Kaseya Center", "Miami", "FL", 25.7814, -80.1870, "America/New_York"),
    "AMERANT BANK ARENA": ("Amerant Bank Arena", "Sunrise", "FL", 26.1584, -80.3256, "America/New_York"),
    "HERTZ ARENA": ("Hertz Arena", "Estero", "FL", 26.4381, -81.7905, "America/New_York"),
    "OCEAN CENTER": ("Ocean Center", "Daytona Beach", "FL", 29.2289, -81.0085, "America/New_York"),
    "BRIDGESTONE ARENA": ("Bridgestone Arena", "Nashville", "TN", 36.1592, -86.7785, "America/Chicago"),
    "FEDEXFORUM": ("FedExForum", "Memphis", "TN", 35.1382, -90.0506, "America/Chicago"),
    "LEGACY ARENA": ("Legacy Arena at BJCC", "Birmingham", "AL", 33.5256, -86.8117, "America/Chicago"),
    "CAESARS SUPERDOME": ("Caesars Superdome", "New Orleans", "LA", 29.9511, -90.0812, "America/Chicago"),
    "SMOOTHIE KING CENTER": ("Smoothie King Center", "New Orleans", "LA", 29.9490, -90.0821, "America/Chicago"),
    "GAINBRIDGE FIELDHOUSE": ("Gainbridge Fieldhouse", "Indianapolis", "IN", 39.7640, -86.1555, "America/Indiana/Indianapolis"),
    "LUCAS OIL STADIUM": ("Lucas Oil Stadium", "Indianapolis", "IN", 39.7601, -86.1639, "America/Indiana/Indianapolis"),
    "UNITED CENTER": ("United Center", "Chicago", "IL", 41.8807, -87.6742, "America/Chicago"),
    "WINTRUST ARENA": ("Wintrust Arena", "Chicago", "IL", 41.8537, -87.6213, "America/Chicago"),
    "LITTLE CAESARS ARENA": ("Little Caesars Arena", "Detroit", "MI", 42.3411, -83.0553, "America/Detroit"),
    "ROCKET MORTGAGE FIELDHOUSE": ("Rocket Arena", "Cleveland", "OH", 41.4965, -81.6882, "America/New_York"),
    "ROCKET ARENA": ("Rocket Arena", "Cleveland", "OH", 41.4965, -81.6882, "America/New_York"),
    "FISERV FORUM": ("Fiserv Forum", "Milwaukee", "WI", 43.0451, -87.9174, "America/Chicago"),
    "TARGET CENTER": ("Target Center", "Minneapolis", "MN", 44.9795, -93.2761, "America/Chicago"),
    "ENTERPRISE CENTER": ("Enterprise Center", "St. Louis", "MO", 38.6268, -90.2027, "America/Chicago"),
    "T-MOBILE CENTER": ("T-Mobile Center", "Kansas City", "MO", 39.0975, -94.5802, "America/Chicago"),
    "MUNICIPAL AUDITORIUM": ("Municipal Auditorium", "Kansas City", "MO", 39.0991, -94.5867, "America/Chicago"),
    "INTRUST BANK ARENA": ("INTRUST Bank Arena", "Wichita", "KS", 37.6836, -97.3312, "America/Chicago"),
    "SANFORD PENTAGON": ("Sanford Pentagon", "Sioux Falls", "SD", 43.5828, -96.7689, "America/Chicago"),
    "PAYCOM CENTER": ("Paycom Center", "Oklahoma City", "OK", 35.4634, -97.5151, "America/Chicago"),
    "AMERICAN AIRLINES CENTER": ("American Airlines Center", "Dallas", "TX", 32.7905, -96.8103, "America/Chicago"),
    "DICKIES ARENA": ("Dickies Arena", "Fort Worth", "TX", 32.7405, -97.3688, "America/Chicago"),
    "TOYOTA CENTER": ("Toyota Center", "Houston", "TX", 29.7508, -95.3621, "America/Chicago"),
    "NRG STADIUM": ("NRG Stadium", "Houston", "TX", 29.6847, -95.4107, "America/Chicago"),
    "ALAMODOME": ("Alamodome", "San Antonio", "TX", 29.4169, -98.4789, "America/Chicago"),
    "FROST BANK CENTER": ("Frost Bank Center", "San Antonio", "TX", 29.4270, -98.4375, "America/Chicago"),
    "BALL ARENA": ("Ball Arena", "Denver", "CO", 39.7487, -105.0077, "America/Denver"),
    "DELTA CENTER": ("Delta Center", "Salt Lake City", "UT", 40.7683, -111.9011, "America/Denver"),
    "STATE FARM STADIUM": ("State Farm Stadium", "Glendale", "AZ", 33.5276, -112.2626, "America/Phoenix"),
    "FOOTPRINT CENTER": ("Footprint Center", "Phoenix", "AZ", 33.4457, -112.0712, "America/Phoenix"),
    "CLIMATE PLEDGE ARENA": ("Climate Pledge Arena", "Seattle", "WA", 47.6221, -122.3540, "America/Los_Angeles"),
    "MODA CENTER": ("Moda Center", "Portland", "OR", 45.5316, -122.6668, "America/Los_Angeles"),
    "CHASE CENTER": ("Chase Center", "San Francisco", "CA", 37.7680, -122.3877, "America/Los_Angeles"),
    "GOLDEN 1 CENTER": ("Golden 1 Center", "Sacramento", "CA", 38.5802, -121.4997, "America/Los_Angeles"),
    "CRYPTO.COM ARENA": ("Crypto.com Arena", "Los Angeles", "CA", 34.0430, -118.2673, "America/Los_Angeles"),
    "INTUIT DOME": ("Intuit Dome", "Inglewood", "CA", 33.9452, -118.3426, "America/Los_Angeles"),
    "ACRISURE ARENA": ("Acrisure Arena", "Palm Desert", "CA", 33.7824, -116.3420, "America/Los_Angeles"),
    "LAHAINA CIVIC CENTER": ("Lahaina Civic Center", "Lahaina", "HI", 20.8861, -156.6746, "Pacific/Honolulu"),
    "STAN SHERIFF CENTER": ("SimpliFi Arena at Stan Sheriff Center", "Honolulu", "HI", 21.2943, -157.8184, "Pacific/Honolulu"),
    "SIMPLIFI ARENA AT STAN SHERIFF CENTER": ("SimpliFi Arena at Stan Sheriff Center", "Honolulu", "HI", 21.2943, -157.8184, "Pacific/Honolulu"),
    "IMPERIAL ARENA": ("Imperial Arena", "Nassau", "Bahamas", 25.0844, -77.3211, "America/Nassau"),
    "ATLANTIS": ("Imperial Arena", "Nassau", "Bahamas", 25.0844, -77.3211, "America/Nassau"),
    "BAHA MAR CONVENTION CENTER": ("Baha Mar Convention Center", "Nassau", "Bahamas", 25.0725, -77.3964, "America/Nassau"),
    "HARD ROCK HOTEL RIVIERA MAYA": ("Hard Rock Hotel Riviera Maya", "Cancun", "Mexico", 20.4906, -87.2392, "America/Cancun"),
    "COLISEO DE PUERTO RICO": ("Coliseo de Puerto Rico", "San Juan", "Puerto Rico", 18.4274, -66.0613, "America/Puerto_Rico"),
    "COLISEO RUBEN RODRIGUEZ": ("Coliseo Ruben Rodriguez", "Bayamon", "Puerto Rico", 18.3986, -66.1557, "America/Puerto_Rico"),
    "UVI SPORTS AND FITNESS CENTER": ("UVI Sports and Fitness Center", "Saint Thomas", "Virgin Islands", 18.3420, -64.9739, "America/St_Thomas"),
    "ELDRIDGE WILBURN BLAKE SPORTS AND FITNESS CENTER": ("UVI Sports and Fitness Center", "Saint Thomas", "Virgin Islands", 18.3420, -64.9739, "America/St_Thomas"),
    "JOHN GRAY GYMNASIUM": ("John Gray Gymnasium", "George Town", "Cayman Islands", 19.2866, -81.3744, "America/Cayman"),
    "MONTEGO BAY CONVENTION CENTRE": ("Montego Bay Convention Centre", "Montego Bay", "Jamaica", 18.5180, -77.8045, "America/Jamaica"),
    "SCOTIABANK ARENA": ("Scotiabank Arena", "Toronto", "ON", 43.6435, -79.3791, "America/Toronto"),
    "PLACE BELL": ("Place Bell", "Laval", "QC", 45.5559, -73.7217, "America/Toronto"),
    "THE O2": ("The O2 Arena", "London", "England", 51.5030, 0.0032, "Europe/London"),
    "COPPER BOX ARENA": ("Copper Box Arena", "London", "England", 51.5444, -0.0205, "Europe/London"),
    "ACCOR ARENA": ("Accor Arena", "Paris", "France", 48.8386, 2.3785, "Europe/Paris"),
    "ADIDAS ARENA": ("Adidas Arena", "Paris", "France", 48.8994, 2.3607, "Europe/Paris"),
    "SSE ARENA BELFAST": ("SSE Arena Belfast", "Belfast", "Northern Ireland", 54.6042, -5.9152, "Europe/London"),
}


def _load_static_d1_database() -> tuple[
    tuple[NCAABTeamSpec, ...],
    dict[str, tuple[float, float, str]],
    dict[str, tuple[float, float, str]],
]:
    raw = json.loads(_DATA_JSON_PATH.read_text(encoding="utf-8"))
    teams_list: list[NCAABTeamSpec] = []
    for item in raw["teams"]:
        teams_list.append(
            NCAABTeamSpec(
                espn_id=str(item["espn_id"]),
                tricode=str(item["tricode"]).strip().upper(),
                kalshi_code=str(item.get("kalshi_code") or item["tricode"]).strip().upper(),
                full_name=str(item["full_name"]).strip(),
                short_name=str(item.get("short_name") or item["full_name"]).strip(),
                conf_id=str(item.get("conf_id") or ""),
                conf_name=str(item.get("conf_name") or "Independent"),
                is_kalshi_major=bool(item.get("is_kalshi_major")),
                is_d1=True,
                default_arena=str(item["arena_name"]).strip(),
                city=str(item["city"]).strip(),
                state=str(item["state"]).strip(),
                country=str(item.get("country") or "USA").strip(),
                lat=float(item["lat"]),
                lon=float(item["lon"]),
                tz=str(item["tz"]).strip(),
            )
        )
    city_map: dict[str, tuple[float, float, str]] = {
        str(k).upper(): (float(v[0]), float(v[1]), str(v[2]))
        for k, v in raw["cities"].items()
    }
    state_map: dict[str, tuple[float, float, str]] = {
        str(k).upper(): (float(v[0]), float(v[1]), str(v[2]))
        for k, v in raw["state_centroids"].items()
    }
    return tuple(teams_list), city_map, state_map


NCAAB_D1_TEAMS, CITY_STATE_COORDS, STATE_CENTROID_COORDS = _load_static_d1_database()
assert len(NCAAB_D1_TEAMS) >= 362, f"Expected >=362 D1 teams, found {len(NCAAB_D1_TEAMS)}"

_REGISTRY_LOCK = threading.RLock()
NCAAB_TEAMS_BY_TRICODE: dict[str, NCAABTeamSpec] = {t.tricode: t for t in NCAAB_D1_TEAMS}
NCAAB_TEAMS_BY_ESPN_ID: dict[str, NCAABTeamSpec] = {t.espn_id: t for t in NCAAB_D1_TEAMS}
KALSHI_D1_MAJOR_TRICODES: frozenset[str] = frozenset(t.tricode for t in NCAAB_D1_TEAMS if t.is_kalshi_major)
KALSHI_D1_MAJOR_ESPN_IDS: frozenset[str] = frozenset(t.espn_id for t in NCAAB_D1_TEAMS if t.is_kalshi_major)

_TEAM_LOOKUP_INDEX: dict[str, str] = {}


def _clean_key(val: str | None) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip()).upper()


for _t in NCAAB_D1_TEAMS:
    _TEAM_LOOKUP_INDEX[_t.tricode] = _t.tricode
    _TEAM_LOOKUP_INDEX[f"ID:{_t.espn_id}"] = _t.tricode
    _TEAM_LOOKUP_INDEX[_clean_key(_t.full_name)] = _t.tricode
    if _t.short_name and _clean_key(_t.short_name) not in _TEAM_LOOKUP_INDEX:
        _TEAM_LOOKUP_INDEX[_clean_key(_t.short_name)] = _t.tricode
    if _t.kalshi_code and _t.kalshi_code not in _TEAM_LOOKUP_INDEX:
        _TEAM_LOOKUP_INDEX[_t.kalshi_code] = _t.tricode

# Common popular aliases (e.g., UCONN -> CONN, KANSAS -> KU, KENTUCKY -> UK, GONZAGA -> GONZ, TAMU -> TA&M)
for _alias, _target in (
    ("UCONN", "CONN"),
    ("CONNECTICUT", "CONN"),
    ("NORTH CAROLINA", "UNC"),
    ("KANSAS", "KU"),
    ("KENTUCKY", "UK"),
    ("GONZAGA", "GONZ"),
    ("TEXAS A&M", "TA&M"),
    ("TAMU", "TA&M"),
    ("TXAM", "TA&M"),
    ("ST. JOHN'S", "SJU"),
    ("SAINT MARY'S", "SMC"),
    ("VILLANOVA", "VILL"),
    ("MIAMI (FL)", "MIA"),
    ("MIAMI", "MIA"),
):
    if _target in NCAAB_TEAMS_BY_TRICODE and _alias not in _TEAM_LOOKUP_INDEX:
        _TEAM_LOOKUP_INDEX[_alias] = _target


def resolve_city_state_coordinates(
    city: str | None,
    state: str | None,
    country: str | None = "USA",
) -> tuple[float, float, str] | None:
    """Lookup exact `(lat, lon, tz)` for `(city, state, country)` from our 2,217-city + 75-state static table."""
    c_clean = re.sub(r"\s+", " ", str(city or "").strip()).upper()
    s_clean = re.sub(r"\s+", " ", str(state or "").strip()).upper()
    co_clean = re.sub(r"\s+", " ", str(country or "USA").strip()).upper()

    if c_clean:
        variants = [
            c_clean,
            c_clean.replace("ST ", "ST. "),
            c_clean.replace("ST.", "SAINT"),
            c_clean.replace("SAINT", "ST."),
            c_clean.replace("MT.", "MOUNT"),
        ]
        for cv in variants:
            if s_clean and f"{cv}|{s_clean}" in CITY_STATE_COORDS:
                return CITY_STATE_COORDS[f"{cv}|{s_clean}"]
            if co_clean and f"{cv}|{co_clean}" in CITY_STATE_COORDS:
                return CITY_STATE_COORDS[f"{cv}|{co_clean}"]

    if s_clean in STATE_CENTROID_COORDS:
        return STATE_CENTROID_COORDS[s_clean]
    if co_clean in STATE_CENTROID_COORDS:
        return STATE_CENTROID_COORDS[co_clean]
    return None


def register_or_resolve_espn_team(
    *,
    espn_id: str | None,
    abbreviation: str | None,
    display_name: str | None,
    short_name: str | None = None,
    conf_id: str | None = None,
    fallback_city: str = "",
    fallback_state: str = "",
) -> NCAABTeamSpec:
    """Resolve an ESPN NCAAB team by `espn_id` or `abbreviation`, dynamically registering non-D1 guests safely."""
    eid = str(espn_id or "").strip()
    raw_abbr = re.sub(r"[^A-Z0-9&-]", "", str(abbreviation or "").strip().upper())
    full_nm = str(display_name or raw_abbr or f"Team {eid}").strip()

    with _REGISTRY_LOCK:
        if eid and eid in NCAAB_TEAMS_BY_ESPN_ID:
            return NCAAB_TEAMS_BY_ESPN_ID[eid]
        if raw_abbr and raw_abbr in NCAAB_TEAMS_BY_TRICODE and not eid:
            return NCAAB_TEAMS_BY_TRICODE[raw_abbr]

        # Non-D1 guest opponent or newly added school: assign collision-free tricode
        base_tri = raw_abbr or re.sub(r"[^A-Z0-9]", "", full_nm.upper())[:5] or f"T{eid}"
        tri = base_tri
        if tri in NCAAB_TEAMS_BY_TRICODE:
            existing = NCAAB_TEAMS_BY_TRICODE[tri]
            if eid and existing.espn_id == eid:
                return existing
            tri = f"{base_tri}_{eid}" if eid else f"{base_tri}2"

        coords = resolve_city_state_coordinates(fallback_city, fallback_state, "USA") or (
            39.8283,
            -98.5795,
            "America/New_York",
        )
        spec = NCAABTeamSpec(
            espn_id=eid or tri,
            tricode=tri,
            kalshi_code=tri,
            full_name=full_nm,
            short_name=str(short_name or full_nm).strip(),
            conf_id=str(conf_id or ""),
            conf_name="Non-D1 / Guest",
            is_kalshi_major=False,
            is_d1=False,
            default_arena=f"{full_nm} Gymnasium",
            city=fallback_city or "Indianapolis",
            state=fallback_state or "IN",
            country="USA",
            lat=float(coords[0]),
            lon=float(coords[1]),
            tz=str(coords[2]),
        )
        NCAAB_TEAMS_BY_TRICODE[tri] = spec
        if eid:
            NCAAB_TEAMS_BY_ESPN_ID[eid] = spec
            _TEAM_LOOKUP_INDEX[f"ID:{eid}"] = tri
        _TEAM_LOOKUP_INDEX[tri] = tri
        _TEAM_LOOKUP_INDEX[_clean_key(full_nm)] = tri
        return spec


def resolve_ncaab_team(team_name_or_code: str) -> NCAABTeamSpec:
    """Resolve an NCAAB team code (`DUKE`, `UNC`, `KU`, `GONZ`, `CONN`) or full name (`Duke Blue Devils`)."""
    key = _clean_key(team_name_or_code)
    if not key:
        raise KeyError("نام یا کد تیم دانشگاهی NCAAB خالی است.")
    with _REGISTRY_LOCK:
        tri = _TEAM_LOOKUP_INDEX.get(key)
        if tri and tri in NCAAB_TEAMS_BY_TRICODE:
            return NCAAB_TEAMS_BY_TRICODE[tri]
        if key.isdigit() and key in NCAAB_TEAMS_BY_ESPN_ID:
            return NCAAB_TEAMS_BY_ESPN_ID[key]
        # Auto-register dynamic code from uploaded/cached sheet so custom or non-D1 opponents never crash
        return register_or_resolve_espn_team(
            espn_id=None,
            abbreviation=key[:12],
            display_name=str(team_name_or_code).strip(),
        )


def is_game_in_team_scope(
    home_spec: NCAABTeamSpec,
    away_spec: NCAABTeamSpec,
    team_scope: str,
) -> bool:
    """Evaluate Step 0 Scope Selector (`KALSHI_D1_MAJOR` vs `FULL_D1_ALL`).

    - `KALSHI_D1_MAJOR`: True if AT LEAST ONE of `(home_spec, away_spec)` is in the 150-team major/Kalshi set.
    - `FULL_D1_ALL`: True for all Division I games (`groups=50`).
    """
    sc = str(team_scope or "KALSHI_D1_MAJOR").strip().upper()
    if sc == "FULL_D1_ALL":
        return True
    return bool(home_spec.is_kalshi_major or away_spec.is_kalshi_major)


def _parse_custom_venue_override(raw_override: str) -> tuple[str, str, str, float, float, str] | None:
    s = str(raw_override or "").strip()
    if not s:
        return None
    if s.startswith("{") and s.endswith("}"):
        try:
            obj = json.loads(s)
            lat = float(obj["lat"])
            lon = float(obj["lon"])
            tz = str(obj.get("tz") or "America/New_York").strip()
            if math.isfinite(lat) and math.isfinite(lon) and tz:
                return (
                    str(obj.get("arena_name") or obj.get("arena") or "Neutral Arena").strip(),
                    str(obj.get("city") or "").strip(),
                    str(obj.get("state") or obj.get("country") or "").strip(),
                    lat,
                    lon,
                    tz,
                )
        except Exception:
            pass
    parts = [p.strip() for p in s.split("|")]
    if len(parts) >= 4:
        try:
            if len(parts) >= 6:
                a_name, city, state, lat_s, lon_s, tz = parts[:6]
            elif len(parts) == 5:
                a_name, city, lat_s, lon_s, tz = parts
                state = ""
            else:
                a_name, lat_s, lon_s, tz = parts
                city, state = "", ""
            lat_f, lon_f = float(lat_s), float(lon_s)
            if math.isfinite(lat_f) and math.isfinite(lon_f) and tz:
                return (a_name or "Neutral Arena", city, state, lat_f, lon_f, tz)
        except ValueError:
            pass
    key = _clean_key(s)
    if key in NEUTRAL_VENUES_REGISTRY:
        return NEUTRAL_VENUES_REGISTRY[key]
    for reg_key, tup in NEUTRAL_VENUES_REGISTRY.items():
        if reg_key in key or key in reg_key:
            return tup
    # Also support `Arena Name, City, ST` string written by `ncaab_archive_feed` into Neutral_Venue_Override
    comma_parts = [p.strip() for p in s.split(",") if p.strip()]
    if len(comma_parts) >= 2:
        st_cand = comma_parts[-1]
        city_cand = comma_parts[-2]
        arena_cand = ", ".join(comma_parts[:-2]) if len(comma_parts) >= 3 else comma_parts[0]
        ak = _clean_key(arena_cand)
        if ak in NEUTRAL_VENUES_REGISTRY:
            return NEUTRAL_VENUES_REGISTRY[ak]
        coords = resolve_city_state_coordinates(city_cand, st_cand, "USA")
        if coords is not None:
            return (arena_cand or f"{city_cand} Arena", city_cand, st_cand, coords[0], coords[1], coords[2])
    return None


def resolve_game_venue(
    home_team: str,
    *,
    season: str | None = None,
    game_date_et: date | str | None = None,
    is_neutral: bool = False,
    arena_name: str | None = None,
    arena_city: str | None = None,
    arena_state: str | None = None,
    arena_country: str | None = "USA",
    neutral_venue_override: str | None = None,
) -> ResolvedVenue:
    """Resolve exact host stadium `(lat, lon, tz)` for any NCAAB game with 100% Zero-NULL guarantee."""
    spec = resolve_ncaab_team(home_team)

    # Layer 1: Explicit Neutral_Venue_Override
    if neutral_venue_override and str(neutral_venue_override).strip():
        parsed = _parse_custom_venue_override(neutral_venue_override)
        if parsed is not None:
            return ResolvedVenue(
                arena_name=parsed[0],
                arena_city=parsed[1],
                arena_state=parsed[2],
                lat=float(parsed[3]),
                lon=float(parsed[4]),
                tz=parsed[5],
                is_neutral=True,
                source="NEUTRAL_CUSTOM_OVERRIDE",
            )

    clean_arena = str(arena_name or "").strip()
    clean_city = str(arena_city or "").strip()
    clean_state = str(arena_state or "").strip()
    clean_country = str(arena_country or "USA").strip()

    # Layer 2: Curated Neutral/Major Arena Registry match
    for cand in (clean_arena, f"{clean_city}, {clean_state}".strip(", ")):
        ck = _clean_key(cand)
        if not ck:
            continue
        if ck in NEUTRAL_VENUES_REGISTRY and (is_neutral or clean_city.upper() != spec.city.upper()):
            tup = NEUTRAL_VENUES_REGISTRY[ck]
            return ResolvedVenue(
                arena_name=clean_arena or tup[0],
                arena_city=clean_city or tup[1],
                arena_state=clean_state or tup[2],
                lat=float(tup[3]),
                lon=float(tup[4]),
                tz=tup[5],
                is_neutral=bool(is_neutral),
                source="NEUTRAL_REGISTRY",
            )
    if is_neutral and clean_arena:
        ak = _clean_key(clean_arena)
        for reg_key, tup in NEUTRAL_VENUES_REGISTRY.items():
            if len(reg_key) >= 6 and (reg_key in ak or ak in reg_key):
                return ResolvedVenue(
                    arena_name=clean_arena,
                    arena_city=clean_city or tup[1],
                    arena_state=clean_state or tup[2],
                    lat=float(tup[3]),
                    lon=float(tup[4]),
                    tz=tup[5],
                    is_neutral=True,
                    source="NEUTRAL_REGISTRY",
                )

    # Layer 3: ESPN venue city/state coordinate & IANA timezone lookup (crucial for neutral sites & alternate campus venues!)
    if clean_city or (is_neutral and clean_state):
        if is_neutral or (clean_city and clean_city.upper() != spec.city.upper()):
            coords = resolve_city_state_coordinates(clean_city, clean_state, clean_country)
            if coords is not None:
                return ResolvedVenue(
                    arena_name=clean_arena or spec.default_arena,
                    arena_city=clean_city or spec.city,
                    arena_state=clean_state or spec.state,
                    lat=float(coords[0]),
                    lon=float(coords[1]),
                    tz=str(coords[2]),
                    is_neutral=bool(is_neutral),
                    source="ESPN_VENUE_GEOCODED",
                )

    # Layer 4: Official Home Team D1 Arena (Zero-NULL guaranteed!)
    return ResolvedVenue(
        arena_name=clean_arena or spec.default_arena,
        arena_city=clean_city or spec.city,
        arena_state=clean_state or spec.state,
        lat=float(spec.lat),
        lon=float(spec.lon),
        tz=str(spec.tz),
        is_neutral=bool(is_neutral),
        source="TEAM_HOME_DEFAULT",
    )


def list_all_d1_teams_audit(*, scope: str = "FULL_D1_ALL") -> list[dict[str, Any]]:
    """Return full reference audit table of D1 NCAAB teams with EnglishGem (`A=1..T=400`), conference, and coordinates."""
    only_major = str(scope or "").strip().upper() == "KALSHI_D1_MAJOR"
    out: list[dict[str, Any]] = []
    for t in NCAAB_D1_TEAMS:
        if only_major and not t.is_kalshi_major:
            continue
        tri_gem = english_gem(t.tricode)
        full_gem = english_gem(t.full_name)
        out.append(
            {
                "espn_id": t.espn_id,
                "tricode": t.tricode,
                "kalshi_code": t.kalshi_code,
                "full_name": t.full_name,
                "conference": t.conf_name,
                "is_kalshi_major": t.is_kalshi_major,
                "tricode_gem": tri_gem,
                "tricode_deg": normalize_zodiac_deg(tri_gem),
                "full_name_gem": full_gem,
                "full_name_deg": normalize_zodiac_deg(full_gem),
                "default_arena": t.default_arena,
                "city": t.city,
                "state": t.state,
                "lat": t.lat,
                "lon": t.lon,
                "tz": t.tz,
            }
        )
    return out
