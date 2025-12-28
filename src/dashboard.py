"""
Live Wealth & Compliance Sentinel Dashboard
Real-time monitoring, alert management, portfolio analysis
"""

import streamlit as st
import os
import json
import redis
import mysql.connector
from mysql.connector import Error as MySQLError
from datetime import datetime
import pandas as pd
from typing import List, Dict, Any
import time

# Import agent components
from src.compliance_agent import ComplianceAgent
from src.vector_search import VectorSearch

# ------------------------------------------------------------------
# Page configuration
# ------------------------------------------------------------------
st.set_page_config(
    page_title="Compliance Sentinel",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ------------------------------------------------------------------
# Custom CSS
# ------------------------------------------------------------------
st.markdown("""
<style>
.main-header { font-size: 2.5rem; font-weight: bold; color: #1f77b4; }
.sub-header { font-size: 1.1rem; color: #666; margin-bottom: 2rem; }
.metric-card { background:#f8f9fa; padding:1.5rem; border-radius:10px; border:1px solid #dee2e6; text-align:center; }
.metric-value { font-size:2.5rem; font-weight:bold; color:#1f77b4; }
.metric-label { font-size:.9rem; color:#666; }
.alert-critical { background:#dc3545; color:white; padding:1rem; border-radius:8px; }
.alert-high { background:#fd7e14; color:white; padding:1rem; border-radius:8px; }
.alert-medium { background:#ffc107; color:#333; padding:1rem; border-radius:8px; }
.status-active { color:#28a745; font-weight:bold; }
.status-critical { color:#dc3545; font-weight:bold; }
</style>
""", unsafe_allow_html=True)

# ------------------------------------------------------------------
# Session state
# ------------------------------------------------------------------
def initialize_session_state():
    defaults = {
        "compliance_agent": None,
        "vector_search": None,
        "redis_client": None,
        "db_conn": None,
        "active_alerts": [],
        "market_data": {},
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

# ------------------------------------------------------------------
# MySQL retry connector (FIX)
# ------------------------------------------------------------------
def connect_mysql_with_retry(retries=10, delay=3):
    for attempt in range(retries):
        try:
            conn = mysql.connector.connect(
                host=os.getenv("MYSQL_HOST", "mysql"),
                port=int(os.getenv("MYSQL_PORT", 3306)),
                database=os.getenv("MYSQL_DB", "compliance_db"),
                user=os.getenv("MYSQL_USER"),
                password=os.getenv("MYSQL_PASSWORD"),
                connection_timeout=5,
            )
            return conn
        except MySQLError:
            if attempt == retries - 1:
                raise
            time.sleep(delay)

# ------------------------------------------------------------------
# Initialize external services
# ------------------------------------------------------------------
def initialize_connections():

    # Redis
    if st.session_state.redis_client is None:
        try:
            r = redis.Redis(
                host=os.getenv("REDIS_HOST", "redis"),
                port=int(os.getenv("REDIS_PORT", 6379)),
                decode_responses=True
            )
            r.ping()
            st.session_state.redis_client = r
        except Exception as e:
            st.error(f"Redis connection failed: {e}")

    # MySQL (with retry)
    if st.session_state.db_conn is None:
        try:
            st.session_state.db_conn = connect_mysql_with_retry()
        except MySQLError as e:
            st.error(f"MySQL connection failed: {e}")

    # Qdrant Vector Search
    if st.session_state.vector_search is None:
        try:
            st.session_state.vector_search = VectorSearch(
                qdrant_host=os.getenv("QDRANT_HOST", "qdrant"),
                qdrant_port=int(os.getenv("QDRANT_PORT", 6333)),
                collection_name="compliance_documents",
            )
        except Exception as e:
            st.warning(f"Vector DB unavailable: {e}")

    # Compliance Agent
    if st.session_state.compliance_agent is None:
        try:
            st.session_state.compliance_agent = ComplianceAgent(
                model_name=st.session_state.get("model_name", "gpt-4-turbo-preview")
            )
        except Exception as e:
            st.error(f"Agent initialization failed: {e}")

# ------------------------------------------------------------------
# Data fetchers
# ------------------------------------------------------------------
def fetch_recent_alerts() -> List[Dict]:
    if not st.session_state.db_conn:
        return []
    try:
        cur = st.session_state.db_conn.cursor(dictionary=True)
        cur.execute("""
            SELECT alert_id, severity, alert_type, message, affected_assets, timestamp
            FROM compliance_alerts
            ORDER BY timestamp DESC
            LIMIT 50
        """)
        rows = cur.fetchall()
        cur.close()

        for r in rows:
            if isinstance(r.get("affected_assets"), str):
                r["affected_assets"] = json.loads(r["affected_assets"])
        return rows
    except MySQLError as e:
        st.error(f"MySQL query failed: {e}")
        return []

def fetch_market_data() -> Dict:
    if not st.session_state.redis_client:
        return {}
    data = {}
    for sym in ["AAPL", "MSFT", "GOOGL", "TSLA", "NVDA"]:
        raw = st.session_state.redis_client.get(f"market:{sym}:latest")
        if raw:
            data[sym] = json.loads(raw)
    return data

# ------------------------------------------------------------------
# UI Components
# ------------------------------------------------------------------
def render_sidebar():
    with st.sidebar:
        st.markdown("## 🛡️ Sentinel Control")

        status = [
            ("Pathway Pipeline", True),
            ("Vector Database", st.session_state.vector_search is not None),
            ("MySQL", st.session_state.db_conn is not None),
            ("Compliance Agent", st.session_state.compliance_agent is not None),
        ]

        for name, ok in status:
            cls = "status-active" if ok else "status-critical"
            txt = "🟢 Active" if ok else "🔴 Offline"
            st.markdown(f"{name}: <span class='{cls}'>{txt}</span>", unsafe_allow_html=True)

        st.markdown("---")

        st.session_state.severity_filter = st.multiselect(
            "Severity", ["CRITICAL", "HIGH", "MEDIUM", "LOW"], default=["CRITICAL", "HIGH"]
        )

        st.session_state.model_name = {
            "GPT-4 Turbo": "gpt-4-turbo-preview",
            "GPT-4": "gpt-4",
            "Claude 3 Opus": "claude-3-opus-20240229",
        }[st.selectbox("AI Model", ["GPT-4 Turbo", "GPT-4", "Claude 3 Opus"])]

        if st.button("🔄 Refresh"):
            st.rerun()

# ------------------------------------------------------------------
def render_overview():
    alerts = fetch_recent_alerts()
    critical = sum(1 for a in alerts if a["severity"] == "CRITICAL")

    doc_count = 0
    if st.session_state.vector_search:
        try:
            doc_count = st.session_state.vector_search.get_collection_size()
        except:
            doc_count = 0

    cols = st.columns(4)
    cols[0].metric("Total Alerts (24h)", len(alerts))
    cols[1].metric("Critical Alerts", critical)
    cols[2].metric("Documents Indexed", doc_count)
    cols[3].metric("Monitoring", "Active")

# ------------------------------------------------------------------
def render_alerts():
    alerts = fetch_recent_alerts()
    if not alerts:
        st.info("No active alerts")
        return
    for a in alerts[:10]:
        cls = f"alert-{a['severity'].lower()}"
        st.markdown(
            f"<div class='{cls}'><b>{a['severity']}</b> | {a['alert_type']}<br>{a['message']}</div>",
            unsafe_allow_html=True,
        )

# ------------------------------------------------------------------
def main():
    st.markdown("<div class='main-header'>🛡️ Live Wealth & Compliance Sentinel</div>", unsafe_allow_html=True)
    st.markdown("<div class='sub-header'>Real-Time Monitoring | Pathway + LangGraph</div>", unsafe_allow_html=True)

    initialize_session_state()
    initialize_connections()
    render_sidebar()

    tab1, tab2, tab3 = st.tabs(["🏠 Dashboard", "🚨 Alerts", "🔍 Document Search"])

    with tab1:
        render_overview()
        render_alerts()

    with tab2:
        render_alerts()

    with tab3:
        q = st.text_input("Search compliance documents")
        if q and st.session_state.vector_search:
            res = st.session_state.vector_search.search(q)
            for r in res:
                st.write(r["text"])

# ------------------------------------------------------------------
if __name__ == "__main__":
    main()
