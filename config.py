MINISTRIES = [
    {
        "name": "Ministry of Development, Public Works and Administration",
        "start_url": "https://www.mdlpa.ro/pages/achizitiipublice",
        "base_url": "https://www.mdlpa.ro",
    },
    {
        "name": "Ministry of Education and Research",
        "start_url": "https://www.edu.ro/achizitii_licitatii",
        "base_url": "https://www.edu.ro",
    },
    {
        "name": "Ministry of Finance",
        "start_url": "https://mfinante.gov.ro/ro/transparenta/achizitii-publice",
        "base_url": "https://mfinante.gov.ro",
    },
]

PLAN_REGEX = (
    r"(plan(ul)?\s+(anual\s+)?(de\s+|al\s+)?achizitii|"
    r"program(ul)?\s+(anual\s+)?(de\s+|al\s+)?achizitii|"
    r"\bpaap\b|\bpap\b)"
)

NAV_REGEX = r"(achizitii|paap|\bpap\b|arhiva|istoric|licitatii|achizitie)"

DOC_EXTENSIONS = (".pdf", ".xlsx", ".xls", ".docx", ".doc", ".zip", ".rar", ".csv", ".ods")

FORBIDDEN_DOMAINS = (
    "e-licitatie.ro",
    "sicap.ai",
    "sicap.ro",
)

ALLOWED_EXTERNAL_DOC_HOSTS = (
    "drive.google.com",
    "docs.google.com",
    "dropbox.com",
    "onedrive.live.com",
)

DB_PATH = "procurement.db"
MAX_DEPTH = 2
MAX_PAGES_PER_MINISTRY = 25
REQUEST_TIMEOUT = 15
REQUEST_DELAY = 0.2

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ro-RO,ro;q=0.9,en;q=0.8",
}