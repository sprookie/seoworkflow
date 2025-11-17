from typing import Any, Dict, List
import re
import requests


def _strip_tags(html: str) -> str:
    html = re.sub(r"<script[\s\S]*?</script>", "", html, flags=re.IGNORECASE)
    html = re.sub(r"<style[\s\S]*?</style>", "", html, flags=re.IGNORECASE)
    return re.sub(r"<[^>]+>", "", html)


def parse_page(url: str) -> Dict[str, Any]:
    page_title = None
    meta_description = None
    h1 = None
    h2_list: List[str] = []
    summary = None
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        html = r.text or ""
        m = re.search(r"<title[^>]*>([\s\S]*?)</title>", html, flags=re.IGNORECASE)
        if m:
            page_title = _strip_tags(m.group(1)).strip() or None
        m = re.search(r"<meta[^>]*name=[\"']description[\"'][^>]*content=[\"']([\s\S]*?)[\"'][^>]*>", html, flags=re.IGNORECASE)
        if m:
            meta_description = _strip_tags(m.group(1)).strip() or None
        else:
            m = re.search(r"<meta[^>]*property=[\"']og:description[\"'][^>]*content=[\"']([\s\S]*?)[\"'][^>]*>", html, flags=re.IGNORECASE)
            if m:
                meta_description = _strip_tags(m.group(1)).strip() or None
        mh1 = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", html, flags=re.IGNORECASE)
        if mh1:
            h1 = _strip_tags(mh1.group(1)).strip() or None
        h2_list = [
            _strip_tags(t).strip()
            for t in re.findall(r"<h2[^>]*>([\s\S]*?)</h2>", html, flags=re.IGNORECASE)
        ]
        text = _strip_tags(html)
        if text:
            summary = (meta_description or " ").strip() or (" ".join(h2_list[:2]).strip() or None) or text[:300].strip()
    except Exception:
        pass
    return {
        "page_title": page_title,
        "meta_description": meta_description,
        "h1": h1,
        "h2_list": h2_list,
        "summary": summary,
        "source_url": url,
    }