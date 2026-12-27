#!/usr/bin/env python3
"""
Add first-level administrative subdivisions that Pensoft treatments cite but
`regions` does not carry.

Distribution parsing drops any place it cannot resolve, so a missing
subdivision silently costs a real record. Rather than adding only the handful
of names seen so far, this fills in the complete first-level set for the
countries our treatments actually reach, so the next batch of papers resolves
without another round of this.

Names follow the existing "Country-Subdivision" convention. Anything already
present in any spelling variant is skipped, so re-running is safe and no
duplicate of "Japan-Kagoshima Pref." is created.

Usage:
    python3 scripts/add_missing_regions.py --dry-run
    python3 scripts/add_missing_regions.py --apply
"""

import argparse
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db

_spec = importlib.util.spec_from_file_location(
    "ipd", str(Path(__file__).parent / "import_pensoft_distributions.py"))
_ipd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ipd)

JAPAN_ISLANDS = ["Honshu", "Shikoku", "Kyushu"]  # Hokkaido already present
JAPAN_PREFECTURES = [
    "Aichi", "Akita", "Aomori", "Chiba", "Ehime", "Fukui", "Fukuoka",
    "Fukushima", "Gifu", "Gunma", "Hiroshima", "Hokkaido", "Hyogo", "Ibaraki",
    "Ishikawa", "Iwate", "Kagawa", "Kagoshima", "Kanagawa", "Kochi",
    "Kumamoto", "Kyoto", "Mie", "Miyagi", "Miyazaki", "Nagano", "Nagasaki",
    "Nara", "Niigata", "Oita", "Okayama", "Okinawa", "Osaka", "Saga",
    "Saitama", "Shiga", "Shimane", "Shizuoka", "Tochigi", "Tokushima",
    "Tokyo", "Tottori", "Toyama", "Wakayama", "Yamagata", "Yamaguchi",
    "Yamanashi",
]
KOREA = [
    "Gyeonggi-do", "Gangwon-do", "Chungcheongbuk-do", "Chungcheongnam-do",
    "Jeollabuk-do", "Jeollanam-do", "Gyeongsangbuk-do", "Gyeongsangnam-do",
    "Jeju-do", "Seoul", "Busan", "Daegu", "Incheon", "Gwangju", "Daejeon",
    "Ulsan", "Sejong",
]
TAIWAN = [
    "Changhua County", "Chiayi City", "Chiayi County", "Hsinchu City",
    "Hsinchu County", "Hualien County", "Kaohsiung City", "Keelung City",
    "Miaoli County", "Nantou County", "New Taipei City", "Penghu County",
    "Pingtung County", "Taichung City", "Tainan City", "Taipei City",
    "Taitung County", "Taoyuan City", "Yilan County", "Yunlin County",
]
SOUTH_AFRICA = [
    "Eastern Cape", "Free State", "Gauteng", "KwaZulu-Natal", "Limpopo",
    "Mpumalanga", "North West", "Northern Cape", "Western Cape",
]
MEXICO = [
    "Aguascalientes", "Baja California", "Baja California Sur", "Campeche",
    "Chiapas", "Chihuahua", "Coahuila", "Colima", "Durango", "Guanajuato",
    "Guerrero", "Hidalgo", "Jalisco", "Mexico", "Mexico City", "Michoacán",
    "Morelos", "Nayarit", "Nuevo León", "Oaxaca", "Puebla", "Querétaro",
    "Quintana Roo", "San Luis Potosí", "Sinaloa", "Sonora", "Tabasco",
    "Tamaulipas", "Tlaxcala", "Veracruz", "Yucatán", "Zacatecas",
]
MADAGASCAR = [
    "Antananarivo", "Antsiranana", "Fianarantsoa", "Mahajanga", "Toamasina",
    "Toliara",
]
# The 19 pre-2018 fylker. The 2014 paper, and the literature generally, uses
# these rather than the post-2020 merged counties.
NORWAY = [
    "Akershus", "Aust-Agder", "Buskerud", "Finnmark", "Hedmark", "Hordaland",
    "Møre og Romsdal", "Nord-Trøndelag", "Nordland", "Oppland", "Oslo",
    "Rogaland", "Sogn og Fjordane", "Sør-Trøndelag", "Telemark", "Troms",
    "Vest-Agder", "Vestfold", "Østfold",
]

ITALY = [
    "Abruzzo", "Aosta Valley", "Apulia", "Basilicata", "Calabria", "Campania",
    "Emilia-Romagna", "Friuli-Venezia Giulia", "Latium", "Liguria",
    "Lombardy", "Marche", "Molise", "Piedmont", "Sardinia", "Sicily",
    "Trentino-Alto Adige", "Tuscany", "Umbria", "Veneto",
]

# Existing rows use the lowercase "region" style: "Ukraine-Lviv region".
UKRAINE = [
    "Cherkasy region", "Chernihiv region", "Chernivtsi region",
    "Dnipropetrovsk region", "Donetsk region", "Ivano-Frankivsk region",
    "Kharkiv region", "Kherson region", "Khmelnytskyi region", "Kirovohrad region",
    "Kyiv region", "Kyiv city", "Luhansk region", "Lviv region", "Mykolaiv region",
    "Odesa region", "Poltava region", "Rivne region", "Sumy region",
    "Ternopil region", "Transcarpathian region", "Vinnytsia region",
    "Volyn region", "Zaporizhzhia region", "Zhytomyr region",
    "Crimea", "Sevastopol",
]

INDIA = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh",
    "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka",
    "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
    "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim",
    "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
]

# The 26 states and the Federal District. Neotropical BDJ papers cite them in
# dwc:stateProvince ("Amazonas", "Pará", "Maranhão"); without them every record
# fell back to country level.
BRAZIL = [
    "Acre", "Alagoas", "Amapá", "Amazonas", "Bahia", "Ceará",
    "Distrito Federal", "Espírito Santo", "Goiás", "Maranhão", "Mato Grosso",
    "Mato Grosso do Sul", "Minas Gerais", "Pará", "Paraíba", "Paraná",
    "Pernambuco", "Piauí", "Rio de Janeiro", "Rio Grande do Norte",
    "Rio Grande do Sul", "Rondônia", "Roraima", "Santa Catarina", "São Paulo",
    "Sergipe", "Tocantins",
]

# The 24 regions plus Callao and Lima Province.
PERU = [
    "Amazonas", "Áncash", "Apurímac", "Arequipa", "Ayacucho", "Cajamarca",
    "Callao", "Cusco", "Huancavelica", "Huánuco", "Ica", "Junín",
    "La Libertad", "Lambayeque", "Lima", "Loreto", "Madre de Dios",
    "Moquegua", "Pasco", "Piura", "Puno", "San Martín", "Tacna", "Tumbes",
    "Ucayali",
]

# The 24 provinces.
ECUADOR = [
    "Azuay", "Bolívar", "Cañar", "Carchi", "Chimborazo", "Cotopaxi", "El Oro",
    "Esmeraldas", "Galápagos", "Guayas", "Imbabura", "Loja", "Los Ríos",
    "Manabí", "Morona Santiago", "Napo", "Orellana", "Pastaza", "Pichincha",
    "Santa Elena", "Santo Domingo de los Tsáchilas", "Sucumbíos", "Tungurahua",
    "Zamora Chinchipe",
]

# The 23 states plus the Capital District and the Federal Dependencies.
VENEZUELA = [
    "Amazonas", "Anzoátegui", "Apure", "Aragua", "Barinas", "Bolívar",
    "Carabobo", "Cojedes", "Delta Amacuro", "Distrito Capital", "Falcón",
    "Guárico", "Lara", "Mérida", "Miranda", "Monagas", "Nueva Esparta",
    "Portuguesa", "Sucre", "Táchira", "Trujillo", "Vargas", "Yaracuy", "Zulia",
    "Dependencias Federales",
]

# The 22 departments.
GUATEMALA = [
    "Alta Verapaz", "Baja Verapaz", "Chimaltenango", "Chiquimula", "El Progreso",
    "Escuintla", "Guatemala", "Huehuetenango", "Izabal", "Jalapa", "Jutiapa",
    "Petén", "Quetzaltenango", "Quiché", "Retalhuleu", "Sacatepéquez",
    "San Marcos", "Santa Rosa", "Sololá", "Suchitepéquez", "Totonicapán", "Zacapa",
]

# The 16 regions, by their short names.
CHILE = [
    "Arica y Parinacota", "Tarapacá", "Antofagasta", "Atacama", "Coquimbo",
    "Valparaíso", "Santiago Metropolitan", "O'Higgins", "Maule", "Ñuble",
    "Biobío", "Araucanía", "Los Ríos", "Los Lagos", "Aysén", "Magallanes",
]

# The 32 departments and the Capital District.
COLOMBIA = [
    "Amazonas", "Antioquia", "Arauca", "Atlántico", "Bogotá", "Bolívar", "Boyacá", "Caldas", "Caquetá",
    "Casanare", "Cauca", "Cesar", "Chocó", "Córdoba", "Cundinamarca", "Guainía", "Guaviare", "Huila",
    "La Guajira", "Magdalena", "Meta", "Nariño", "Norte de Santander", "Putumayo", "Quindío", "Risaralda",
    "San Andrés y Providencia", "Santander", "Sucre", "Tolima", "Valle del Cauca", "Vaupés", "Vichada",
]

# The 7 provinces.
COSTA_RICA = [
    "Alajuela", "Cartago", "Guanacaste", "Heredia", "Limón", "Puntarenas", "San José",
]

# The 9 departments.
BOLIVIA = [
    "Beni", "Chuquisaca", "Cochabamba", "La Paz", "Oruro", "Pando", "Potosí", "Santa Cruz", "Tarija",
]

# The 10 provinces and 3 provincial comarcas.
PANAMA = [
    "Bocas del Toro", "Chiriquí", "Coclé", "Colón", "Darién", "Herrera", "Los Santos", "Panamá",
    "Panamá Oeste", "Veraguas", "Emberá-Wounaan", "Guna Yala", "Ngäbe-Buglé",
]

# The 18 departments.
HONDURAS = [
    "Atlántida", "Choluteca", "Colón", "Comayagua", "Copán", "Cortés", "El Paraíso", "Francisco Morazán",
    "Gracias a Dios", "Intibucá", "Islas de la Bahía", "La Paz", "Lempira", "Ocotepeque", "Olancho",
    "Santa Bárbara", "Valle", "Yoro",
]

# The 15 departments and 2 autonomous regions.
NICARAGUA = [
    "Boaco", "Carazo", "Chinandega", "Chontales", "Estelí", "Granada", "Jinotega", "León", "Madriz",
    "Managua", "Masaya", "Matagalpa", "Nueva Segovia", "Río San Juan", "Rivas",
    "North Caribbean Coast", "South Caribbean Coast",
]

# The 6 districts.
BELIZE = ["Belize", "Cayo", "Corozal", "Orange Walk", "Stann Creek", "Toledo"]

# The 10 districts.
SURINAME = [
    "Brokopondo", "Commewijne", "Coronie", "Marowijne", "Nickerie", "Para", "Paramaribo", "Saramacca",
    "Sipaliwini", "Wanica",
]

# The 23 provinces and the capital.
ARGENTINA = [
    "Buenos Aires", "Buenos Aires City", "Catamarca", "Chaco", "Chubut", "Córdoba", "Corrientes",
    "Entre Ríos", "Formosa", "Jujuy", "La Pampa", "La Rioja", "Mendoza", "Misiones", "Neuquén",
    "Río Negro", "Salta", "San Juan", "San Luis", "Santa Cruz", "Santa Fe", "Santiago del Estero",
    "Tierra del Fuego", "Tucumán",
]

# parent region name -> subdivisions. Taiwan's counties hang off the existing
# "China-Taiwan" row, matching how "Taiwan-Nantou County" is already filed.
PLAN = [
    ("Japan", "Japan", JAPAN_ISLANDS + JAPAN_PREFECTURES),
    ("Korea", "Korea", KOREA),
    ("China-Taiwan", "Taiwan", TAIWAN),
    ("South Africa", "South Africa", SOUTH_AFRICA),
    ("Mexico", "Mexico", MEXICO),
    ("Madagascar", "Madagascar", MADAGASCAR),
    ("India", "India", INDIA),
    ("Ukraine", "Ukraine", UKRAINE),
    ("Italy", "Italy", ITALY),
    ("Norway", "Norway", NORWAY),
    ("Brazil", "Brazil", BRAZIL),
    ("Peru", "Peru", PERU),
    ("Ecuador", "Ecuador", ECUADOR),
    ("Venezuela", "Venezuela", VENEZUELA),
    ("Guatemala", "Guatemala", GUATEMALA),
    ("Chile", "Chile", CHILE),
    ("Colombia", "Colombia", COLOMBIA),
    ("Costa Rica", "Costa Rica", COSTA_RICA),
    ("Bolivia", "Bolivia", BOLIVIA),
    ("Panama", "Panama", PANAMA),
    ("Honduras", "Honduras", HONDURAS),
    ("Nicaragua", "Nicaragua", NICARAGUA),
    ("Belize", "Belize", BELIZE),
    ("Suriname", "Suriname", SURINAME),
    ("Argentina", "Argentina", ARGENTINA),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect_db()
    cur = conn.cursor()
    resolver = _ipd.Resolver(cur)

    added = skipped = 0
    for parent_name, prefix, subs in PLAN:
        cur.execute("SELECT id FROM regions WHERE name = ? COLLATE NOCASE", (parent_name,))
        row = cur.fetchone()
        if not row:
            print(f"  parent region {parent_name!r} not found — skipping its subdivisions")
            continue
        parent_id = row[0]
        for sub in subs:
            full = f"{prefix}-{sub}"
            if resolver._region(full):
                skipped += 1
                continue
            added += 1
            print(f"  + {full}")
            if args.apply:
                cur.execute(
                    "INSERT INTO regions (name, region_type, parent_region_id) "
                    "VALUES (?, 'subdivision', ?)", (full, parent_id))

    if args.apply:
        conn.commit()
    print(f"\n{'Added' if args.apply else 'Would add'} {added} regions; "
          f"{skipped} already present.")
    conn.close()


if __name__ == "__main__":
    main()
