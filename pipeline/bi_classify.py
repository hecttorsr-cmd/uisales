"""Port of Utah Inflatables Power BI classification (Tipo Cliente + Subsegmento B2B + Segment grouping)."""

FREE = {'gmail.com', 'yahoo.com', 'hotmail.com', 'msn.com', 'icloud.com', 'aol.com', 'live.com', 'outlook.com'}


def tipo_cliente(company, email):
    """B2B if company present; otherwise B2C only when email is a consumer-free domain (calibrated on prior Call List)."""
    if company and str(company).strip():
        return 'B2B'
    dom = str(email).lower().split('@')[-1].strip() if email else ''
    return 'B2C' if dom in FREE else 'B2B'


def _any(s, keys):
    return any(k in s for k in keys)


def subsegmento_b2b(company):
    u = (str(company) if company else '').upper()
    if _any(u, ["CITY OF", "COUNTY", "MUNICIPAL", "TOWN OF", "TOWNSHIP", "PARKS AND REC", "PARKS & REC", "DEPARTMENT",
                "DIVISION OF", "FIRE DEPT", "POLICE", "AIR FORCE", "ARMY", "NAVY", "MILITARY", " CITY", " DAYS", " FEST",
                "FESTIVAL", "CARNIVAL", "TOWN FALL"]):
        return "Gobierno/Eventos Municipales"
    if _any(u, ["ELEMENTARY", "MIDDLE SCHOOL", "HIGH SCHOOL", "JUNIOR HIGH", "JR HIGH", "ACADEMY", "SCHOOL DISTRICT",
                "PTA", "PTO"]) or ("SCHOOL" in u and "PRESCHOOL" not in u and "OLD SCHOOL" not in u):
        return "Educación K-12"
    if _any(u, ["UNIVERSITY", "COLLEGE", "BYU", "U OF U", "USU", "UVU", "UTAH STATE"]):
        return "Educación Superior"
    if _any(u, ["DAYCARE", "PRESCHOOL", "CHILDCARE", "LEARNING CENTER", "MONTESSORI"]):
        return "Educación Temprana"
    if _any(u, ["CHURCH", "WARD", "STAKE", "LDS", "RELIEF SOCIETY", "PARISH", "MINISTRY", "CONGREGATION", "TEMPLE",
                "OUR LADY"]):
        return "Religioso"
    if _any(u, ["PRODUCTIONS", "ENTERTAINMENT", "EVENTS", "RENTALS", "PARTY", "DJ"]):
        return "Productoras/Eventos"
    if _any(u, ["HOSPITAL", "CLINIC", "MEDICAL", "HEALTH", "PHARMA", "SHRINER"]):
        return "Salud"
    if _any(u, ["RESORT", "HOTEL", "REGIS", "MARRIOTT", "HILTON", "HYATT", "LODGE", "INN"]):
        return "Hospitalidad"
    if _any(u, ["FOUNDATION", "NONPROFIT", "NON-PROFIT", "ASSOCIATION", "CHARITY", "COMMUNITY CENTER", "YMCA",
                "BOYS AND GIRLS", "BOY SCOUTS", "GIRL SCOUTS", "ODYSSEY HOUSE", "YOUTH CENTER"]):
        return "ONG/Comunidad"
    if _any(u, ["DOTERRA", "ADOBE", "FRITO", "BAMBOOHR", "DOMO", "PODIUM", "EXTRA SPACE", "TEVA", "FLEX", "STADLER",
                "REEF"]):
        return "Corporativo Enterprise"
    if _any(u, ["HOA", "HOMEOWNERS", "NEIGHBORHOOD", "APARTMENTS", "TOWNHOMES"]):
        return "HOA/Residencial"
    if _any(u, ["LAW FIRM", "LLP", "INSURANCE", "FINANCIAL", "BANK", "CREDIT UNION"]):
        return "Servicios Profesionales"
    if _any(u, ["CONSTRUCTION", "BUILDERS", "CONTRACTOR"]):
        return "Construcción"
    return "PYME/Otros"


SEG_MAP = {
    "Gobierno/Eventos Municipales": "Public Sector",
    "Educación K-12": "Education", "Educación Superior": "Education", "Educación Temprana": "Education",
    "Religioso": "Faith",
    "Productoras/Eventos": "Events/Resale",
    "Salud": "Healthcare",
    "ONG/Comunidad": "Community", "HOA/Residencial": "Community",
    "Corporativo Enterprise": "Corporate", "Hospitalidad": "Corporate", "Servicios Profesionales": "Corporate",
    "Construcción": "Corporate",
    "PYME/Otros": "SMB",
}


def classify(company, email):
    t = tipo_cliente(company, email)
    if t == 'B2C':
        return t, '', 'Consumer'
    sub = subsegmento_b2b(company)
    return t, sub, SEG_MAP[sub]
