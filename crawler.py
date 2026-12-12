import argparse
import re
import time
import unicodedata
from collections import deque
from typing import Callable, Dict, List, Optional, Set
from urllib.parse import unquote, urljoin, urlparse

import pandas as pd
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from config import (
    ALLOWED_EXTERNAL_DOC_HOSTS,
    DOC_EXTENSIONS,
    FORBIDDEN_DOMAINS,
    HEADERS,
    MAX_DEPTH,
    MAX_PAGES_PER_MINISTRY,
    MINISTRIES,
    NAV_REGEX,
    PLAN_REGEX,
    REQUEST_DELAY,
    REQUEST_TIMEOUT,
)
from database import save_plans

GENERIC_ANCHOR_TEXTS = {
    "descarca",
    "download",
    "pdf",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "click",
    "click aici",
    "aici",
    "vezi",
    "vezi document",
    "detalii",
    "fisier",
    "document",
    "anexa",
}

UPLOAD_PATH_HINTS = (
    "/wp-content/uploads/",
    "/sites/default/files/",
    "/fisiere/",
    "/uploads/",
    "/attachments/",
    "/download",
    "/media/",
    "/documente/",
    "/documents/",
)


def normalize_text(text: str) -> str:
    if not text:
        return ""
    nfd = unicodedata.normalize("NFD", text.lower())
    without_accents = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    cleaned = re.sub(r"[_-]+", " ", without_accents)
    return re.sub(r"\s+", " ", cleaned).strip()


def get_clean_host(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def is_forbidden_source(url: str) -> bool:
    host = get_clean_host(url)
    return any(forbidden in host for forbidden in FORBIDDEN_DOMAINS)


def is_same_ministry_domain(url: str, base_url: str) -> bool:
    return get_clean_host(url) == get_clean_host(base_url)


def is_document_link(url: str) -> bool:
    parsed = urlparse(url)
    path_lower = parsed.path.lower()
    full_lower = url.lower()
    host = get_clean_host(url)

    ext_pattern = "|".join(re.escape(ext) for ext in DOC_EXTENSIONS)
    if re.search(rf"({ext_pattern})(?:$|\?|#|&)", full_lower):
        return True
    if any(allowed in host for allowed in ALLOWED_EXTERNAL_DOC_HOSTS):
        return True
    if any(hint in path_lower for hint in UPLOAD_PATH_HINTS):
        return True
    return False


def extract_year(*sources: str) -> str:
    for source in sources:
        if not source:
            continue
        match = re.search(r"\b(201[5-9]|202[0-7])\b", source)
        if match:
            return match.group(1)
    return "Unknown"


def extract_clean_title(
    anchor_text: str,
    container_text: str,
    section_heading: str,
    title_attr: str,
    doc_url: str,
) -> str:
    norm_anchor = normalize_text(anchor_text)

    if len(anchor_text) >= 6 and norm_anchor not in GENERIC_ANCHOR_TEXTS:
        if section_heading and not re.search(PLAN_REGEX, norm_anchor):
            return f"{section_heading} - {anchor_text}"[:250]
        return anchor_text[:250]

    if container_text and len(container_text) >= 6:
        return container_text[:250]

    if title_attr and len(title_attr) >= 6:
        return title_attr[:250]

    filename = unquote(urlparse(doc_url).path.split("/")[-1])
    return (filename or doc_url)[:250]


def fetch_html(page, url: str, verbose: bool = False) -> Optional[str]:
    if is_document_link(url):
        return None
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=REQUEST_TIMEOUT * 1000)
        if not resp or resp.status >= 400:
            if verbose:
                code = resp.status if resp else "No response"
                print(f"      [!] HTTP {code} while accessing {url}")
            return None

        content_type = resp.headers.get("content-type", "").lower()
        if content_type and "text/html" not in content_type and "application/xhtml+xml" not in content_type:
            return None

        page.wait_for_timeout(1200)
        html = page.content()
        head_norm = normalize_text(html[:2500])
        if "pagina nu a fost gasita" in head_norm or "page not found" in head_norm:
            return None
        return html
    except Exception as exc:
        if verbose:
            print(f"      [!] Error accessing {url}: {exc}")
        return None


def resolve_start_url(page, ministry: Dict[str, str], verbose: bool = False) -> Optional[str]:
    if fetch_html(page, ministry["start_url"], verbose=verbose) is not None:
        return ministry["start_url"]

    if verbose:
        print(f"      [~] Auto-searching procurement section from {ministry['base_url']}...")

    home_html = fetch_html(page, ministry["base_url"], verbose=verbose)
    if not home_html:
        return None

    soup = BeautifulSoup(home_html, "html.parser")
    fallback_candidate = None

    for tag in soup.find_all("a", href=True):
        abs_url = urljoin(ministry["base_url"], tag["href"]).split("#")[0]
        if not is_same_ministry_domain(abs_url, ministry["base_url"]):
            continue
        link_info = normalize_text(f"{tag.get_text(' ', strip=True)} {abs_url}")
        if "achizitii publice" in link_info:
            return abs_url
        if "achizitii" in link_info and not fallback_candidate:
            fallback_candidate = abs_url

    return fallback_candidate or ministry["base_url"]


def crawl_ministry(page, ministry: Dict[str, str], verbose: bool = False) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    seen_doc_urls: Set[str] = set()
    visited_pages: Set[str] = set()

    entry_url = resolve_start_url(page, ministry, verbose=verbose)
    if not entry_url:
        return results

    if verbose and entry_url != ministry["start_url"]:
        print(f"      [~] Resolved URL: {entry_url}")

    queue = deque([(entry_url, 0)])

    while queue and len(visited_pages) < MAX_PAGES_PER_MINISTRY:
        current_url, depth = queue.popleft()
        clean_page_url = current_url.split("#")[0]

        if clean_page_url in visited_pages:
            continue
        visited_pages.add(clean_page_url)

        html = fetch_html(page, clean_page_url, verbose=verbose)
        if not html:
            continue

        soup = BeautifulSoup(html, "html.parser")
        h1_tag = soup.find("h1")
        page_title = h1_tag.get_text(" ", strip=True) if h1_tag else ""
        if not page_title and soup.title:
            page_title = soup.title.get_text(" ", strip=True)

        for chrome_tag in soup.find_all(["header", "nav", "footer", "aside"]):
            chrome_tag.decompose()

        for tag in soup.find_all("a", href=True):
            raw_href = tag["href"].strip()
            if not raw_href or raw_href.startswith(("mailto:", "tel:", "javascript:", "#")):
                continue

            abs_url = urljoin(clean_page_url, raw_href).split("#")[0]

            if is_forbidden_source(abs_url):
                continue

            anchor_text = re.sub(r"\s+", " ", tag.get_text(" ", strip=True)).strip()
            title_attr = (tag.get("title") or "").strip()

            parent = tag.find_parent(["li", "tr", "p", "td", "article", "div"])
            container_text = ""
            if parent:
                raw_parent_text = re.sub(r"\s+", " ", parent.get_text(" ", strip=True)).strip()
                if len(raw_parent_text) <= 350:
                    container_text = raw_parent_text

            prev_heading = tag.find_previous(["h1", "h2", "h3", "h4"])
            section_heading = (
                re.sub(r"\s+", " ", prev_heading.get_text(" ", strip=True)).strip()
                if prev_heading
                else ""
            )
            if len(section_heading) > 180:
                section_heading = ""

            decoded_url = unquote(abs_url)
            combined_norm = normalize_text(
                f"{anchor_text} {title_attr} {container_text} {section_heading} {page_title} {decoded_url}"
            )

            is_doc = is_document_link(abs_url)
            matches_plan = bool(re.search(PLAN_REGEX, combined_norm))

            if matches_plan and is_doc:
                if abs_url not in seen_doc_urls:
                    seen_doc_urls.add(abs_url)
                    final_title = extract_clean_title(
                        anchor_text, container_text, section_heading, title_attr, abs_url
                    )
                    plan_year = extract_year(
                        final_title, decoded_url, container_text, section_heading, page_title
                    )

                    results.append(
                        {
                            "ministry": ministry["name"],
                            "title": final_title,
                            "year": plan_year,
                            "document_url": abs_url,
                            "source_page": clean_page_url,
                        }
                    )

            elif not is_doc and depth < MAX_DEPTH:
                if is_same_ministry_domain(abs_url, ministry["base_url"]) and abs_url not in visited_pages:
                    nav_context = normalize_text(f"{anchor_text} {section_heading} {decoded_url}")
                    if re.search(NAV_REGEX, nav_context):
                        queue.append((abs_url, depth + 1))

        time.sleep(REQUEST_DELAY)

    if verbose:
        print(f"      -> Pages crawled: {len(visited_pages)} | Documents found: {len(results)}")

    return results


def run_all_crawlers(
    save_to_db: bool = True,
    progress_callback: Optional[Callable[[str, int, int], None]] = None,
    verbose: bool = False,
) -> List[Dict[str, str]]:
    all_results: List[Dict[str, str]] = []
    total = len(MINISTRIES)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            locale="ro-RO",
            ignore_https_errors=True,
        )
        page = context.new_page()

        for idx, ministry in enumerate(MINISTRIES, start=1):
            if progress_callback:
                progress_callback(f"Crawling: {ministry['name']}...", idx - 1, total)
            else:
                print(f"[{idx}/{total}] Crawling: {ministry['name']} ({ministry['start_url']})...")

            ministry_results = crawl_ministry(page, ministry, verbose=verbose)
            all_results.extend(ministry_results)

        browser.close()

    if progress_callback:
        progress_callback("Crawling completed!", total, total)

    if save_to_db:
        save_plans(all_results, clear_previous=True)

    return all_results


def export_filtered_csv(
    plans: List[Dict[str, str]],
    output_file: str,
    ministry_filter: Optional[str] = None,
    year_filter: Optional[str] = None,
) -> int:
    df = pd.DataFrame(plans)
    if df.empty:
        df = pd.DataFrame(columns=["ministry", "title", "year", "document_url", "source_page"])
    else:
        if ministry_filter:
            norm_filter = normalize_text(ministry_filter)
            df = df[df["ministry"].apply(lambda m: norm_filter in normalize_text(m))]
        if year_filter:
            df = df[df["year"].astype(str).str.strip() == str(year_filter).strip()]

    export_df = df[["ministry", "title", "year", "document_url", "source_page"]].rename(
        columns={
            "ministry": "Ministry",
            "title": "Document title",
            "year": "Plan year",
            "document_url": "Direct document link",
            "source_page": "Official source page",
        }
    )
    export_df.to_csv(output_file, index=False, encoding="utf-8-sig")
    return len(export_df)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Crawler for public procurement plans (PAP / PAAP) of Romanian ministries."
    )
    parser.add_argument(
        "--ministry",
        type=str,
        default=None,
        help="Filter results by ministry name.",
    )
    parser.add_argument(
        "--year",
        type=str,
        default=None,
        help="Filter results by plan year (e.g., '2025' or 'Unknown').",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="public_procurement_plans.csv",
        help="Output CSV file name.",
    )
    args = parser.parse_args()

    collected = run_all_crawlers(save_to_db=True, verbose=True)
    exported_count = export_filtered_csv(
        collected,
        output_file=args.output,
        ministry_filter=args.ministry,
        year_filter=args.year,
    )
    print(f"\nExport completed: {exported_count} documents saved to '{args.output}'.")