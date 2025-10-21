import os
import re
import requests
from bs4 import BeautifulSoup
import pandas as pd
from fpdf import FPDF
import streamlit as st

# === API CONFIGURATION ===
API_KEY = os.getenv("CONGRESS_GOV_API_KEY", "YOUR_CONGRESS_GOV_API_KEY")
BASE_URL = "https://api.congress.gov/v3/hearing"

# === IDEOLOGY TERM DICTIONARY ===
TERM_DICTIONARY = {
    # Left-Leaning
    "choice": -1, "justice": -1, "rights": -1, "autonomy": -1, "access": -1,
    "equality": -1, "affordable care": -1, "women's choice": -1, "forced pregnancy": -1,
    "controlling womens' bodies": -1, "freedom to choose": -1, "stripped": -1,
    # Right-Leaning
    "unborn": 1, "life": 1, "protect": 1, "moral": 1, "agenda": 1,
    "fear-mongering": 1, "radical": 1, "government mandate": 1, "overregulation": 1,
    "takeover": 1, "taxpayer funds": 1, "fraud": 1, "criminal": 1,
    # Neutral
    "evidence": 0, "data": 0, "research": 0, "compromise": 0, "discussion": 0,
    "unity": 0, "bipartisan": 0, "agreement": 0, "common ground": 0
}

# === PROMPT FOR ANALYSIS ===
ANALYSIS_PROMPT = """
Analyze the transcript and return:
Actor | Quotation | Page | Theme/Value | Tone Score | Ideology Score
Only use text provided. Support every claim with direct quotes.
"""

# === HELPERS ===
def get_congress_from_year(year):
    year = int(year)
    if 2017 <= year <= 2018: return 115
    if 2019 <= year <= 2020: return 116
    if 2021 <= year <= 2022: return 117
    if 2023 <= year <= 2024: return 118
    if 2025 <= year <= 2026: return 119
    return None

def search_hearings_by_topic_and_years(topic, start_year, end_year):
    hearings = []
    for year in range(start_year, end_year + 1):
        congress = get_congress_from_year(year)
        if not congress: continue
        url = f"{BASE_URL}/{congress}"
        params = {"api_key": API_KEY, "query": topic, "format": "json"}
        try:
            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                for item in data.get("hearings", []):
                    if topic.lower() in item.get("title", "").lower():
                        hearings.append(item)
        except Exception as e:
            st.warning(f"Error: {e}")
    return hearings

def scrape_transcript_text(url):
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, 'html.parser')
        for elem in soup(['script', 'style', 'nav', 'footer']): elem.decompose()
        text = soup.get_text(' ', strip=True)
        return text
    except Exception as e:
        st.error(f"Failed: {e}")
        return ""

def call_perplexity_api(prompt, api_key):
    url = "https://api.perplexity.ai/chat/completions"
    payload = {
        "model": "llama-3.1-sonar-large-128k-chat",
        "messages": [{"role": "user", "content": prompt}]
    }
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        response = requests.post(url, json=payload, headers=headers, timeout=60)
        return response.json()["choices"][0]["message"]["content"] if response.ok else None
    except Exception as e:
        st.error(f"API Error: {e}")
        return None

def parse_api_response(response_text):
    lines = response_text.strip().split('\n')
    data = []
    for line in lines:
        if '|' in line:
            parts = [p.strip() for p in line.split('|')]
            if len(parts) == 6:
                data.append({
                    "Actor": parts[0], "Quotation": parts[1], "Page": parts[2],
                    "Theme/Value": parts[3], "Tone Score": parts[4], "Ideology Score": parts[5]
                })
    return pd.DataFrame(data) if data else pd.DataFrame(columns=[
        "Actor", "Quotation", "Page", "Theme/Value", "Tone Score", "Ideology Score"
    ])

def export_to_csv(df):
    return df.to_csv(index=False).encode('utf-8')

def export_to_pdf(df, filename="results.pdf"):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=10)
    for _, row in df.iterrows():
        line = " | ".join(str(v) for v in row.values)
        pdf.cell(0, 8, txt=line, ln=True)
    pdf.output(filename)
    return filename

# === STREAMLIT UI ===
st.title("🏛️ Congressional Hearing Analyzer")
st.markdown("Search public hearings by topic and year")

method = st.radio("Input Method", ["Search by Topic & Year", "Enter URL"])

# Search by topic & year
if method == "Search by Topic & Year":
    topic = st.text_input("Topic (e.g., healthcare)")
    col1, col2 = st.columns(2)
    start_year = col1.number_input("Start Year", 2017, 2025, 2021)
    end_year = col2.number_input("End Year", start_year, 2025, 2023)
else:
    url_input = st.text_input("URL")

# API Key
perplexity_key = st.text_input("Perplexity API Key", type="password")

# Analyze
if st.button("Analyze"):
    transcript_text = ""
    
    if method == "Search by Topic & Year":
        if not topic.strip():
            st.error("Enter topic")
        else:
            with st.spinner("Searching..."):
                hearings = search_hearings_by_topic_and_years(topic, start_year, end_year)
            if not hearings:
                st.warning("No hearings found")
            else:
                for h in hearings:
                    st.markdown(f"🔹 **{h['title']}** ({h['date']})")
                    if st.button("Analyze", key=h['jacketNumber']):
                        transcript_text = scrape_transcript_text(h.get('url', ''))
    else:
        if url_input:
            transcript_text = scrape_transcript_text(url_input)

    if transcript_text:
        with st.spinner("Analyzing..."):
            full_prompt = f"{ANALYSIS_PROMPT}\n\n{transcript_text[:100000]}"
            response = call_perplexity_api(full_prompt, perplexity_key)

        if response:
            st.success("Done!")
            df = parse_api_response(response)
            st.dataframe(df, use_container_width=True)
            col1, col2 = st.columns(2)
            csv = export_to_csv(df)
            col1.download_button("CSV", csv, "results.csv")
            pdf_path = export_to_pdf(df)
            with open(pdf_path, "rb") as f:
                col2.download_button("PDF", f, "results.pdf")
            os.remove(pdf_path)

st.caption("Uses public U.S. data. No storage.")
