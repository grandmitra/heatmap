import streamlit as st
import pandas as pd
import plotly.graph_objects as go

# --- 1. CONFIGURATION ---
st.set_page_config(page_title="Konoha Ops Pro", layout="wide", initial_sidebar_state="collapsed")

st.markdown("""
    <style>
    .main { padding: 0rem 0rem; }
    .map-container { display: grid; grid-template-columns: 3.5fr 1fr; gap: 10px; padding: 10px; }
    @media (max-width: 768px) {
        .map-container { grid-template-columns: 1fr; }
        .legend-col { display: none !important; }
    }
    .legend-col { background-color: #f8f9fa; padding: 15px; border-radius: 12px; border: 1px solid #ddd; }
    .stMultiSelect label, .stSelectbox label, .stTextInput label { font-weight: bold; color: #333; }
    </style>
    """, unsafe_allow_html=True)

# IDs
SHEET_ID_MASTER = '1Ov3nggLzpDQPkMyfoJtT8i4Goe1MLJ2t6AFRFspi_X8'
SHEET_ID_SO = '1mjjDF1ETjOB_eTI6ChI6dqvg0wf9aCa7cJwx0x2K3No'


def _clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Bersihkan header kolom termasuk yang kosong/NaN agar aman dari .upper()."""
    if df is None or df.empty:
        return pd.DataFrame()
    new_cols = []
    seen = {}
    for i, col in enumerate(df.columns):
        if pd.isna(col):
            name = f"UNNAMED_{i}"
        else:
            name = str(col).strip()
            if not name or name.lower() == "nan":
                name = f"UNNAMED_{i}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 0
        new_cols.append(name)
    df = df.copy()
    df.columns = new_cols
    return df


def _normalize_aliases(df: pd.DataFrame, alias_map: dict) -> pd.DataFrame:
    """Rename kolom berdasarkan padanan uppercase tanpa menimpa kolom target yang sudah ada."""
    if df.empty:
        return df
    rename_dict = {}
    existing = set(df.columns)
    for col in df.columns:
        key = str(col).strip().upper()
        if key in alias_map:
            target = alias_map[key]
            if target != col and target not in existing:
                rename_dict[col] = target
                existing.add(target)
    return df.rename(columns=rename_dict)


def _extract_drive_id(val) -> str:
    if pd.isna(val):
        return ""
    s = str(val).strip()
    if not s or s.lower() == "nan":
        return ""
    if s.startswith("http"):
        return s
    return f"https://lh3.googleusercontent.com/d/{s}"


# --- 2. DATA ENGINE ---
@st.cache_data(ttl=300)
def load_data_pro():
    def read_sheet(sheet_id: str, sheet_name: str) -> pd.DataFrame:
        url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={sheet_name}"
        return pd.read_csv(url)

    df_master = _clean_columns(read_sheet(SHEET_ID_MASTER, "Master_Lokasi"))
    df_peta = _clean_columns(read_sheet(SHEET_ID_MASTER, "Peta_Lantai"))
    df_items = _clean_columns(read_sheet(SHEET_ID_MASTER, "Data"))
    df_so_raw = _clean_columns(read_sheet(SHEET_ID_SO, "database_stokopname"))
    df_stat_lok = _clean_columns(read_sheet(SHEET_ID_SO, "stat_lok"))

    df_master = _normalize_aliases(df_master, {
        "URL": "FOTO_RAK",
        "LOKASI": "Lokasi",
        "KODE LOKASI": "Lokasi",
        "KODE_LOKASI": "Lokasi",
        "NAMA_LOKASI": "nama_lokasi",
        "NAMA LOKASI": "nama_lokasi",
        "LANTAI": "Lantai",
        "X": "X",
        "Y": "Y",
    })
    df_peta = _normalize_aliases(df_peta, {
        "URL": "URL_PETA",
        "LANTAI": "Lantai",
    })
    common_aliases = {
        "LOKASI": "Lokasi",
        "KODE LOKASI": "Lokasi",
        "KODE_LOKASI": "Lokasi",
        "DESKRIPSI": "Nama_Barang",
        "NAMA_BARANG": "Nama_Barang",
        "NAMA BARANG": "Nama_Barang",
        "KATEGORI": "Kategori",
        "SATUAN": "Satuan",
        "STATUS": "STATUS",
    }
    df_items = _normalize_aliases(df_items, common_aliases)
    df_so_raw = _normalize_aliases(df_so_raw, common_aliases)
    df_stat_lok = _normalize_aliases(df_stat_lok, common_aliases)

    for req in ["X", "Y", "Lokasi"]:
        if req not in df_master.columns:
            raise ValueError(f"Kolom wajib '{req}' tidak ditemukan di Master_Lokasi. Kolom ada: {list(df_master.columns)}")

    df_master["Lokasi"] = df_master["Lokasi"].astype(str).str.strip()
    if "Lantai" not in df_master.columns:
        df_master["Lantai"] = "Lantai 1"
    df_master["Lantai"] = df_master["Lantai"].fillna("Tanpa Lantai").astype(str).str.strip()

    if "nama_lokasi" not in df_master.columns:
        df_master["nama_lokasi"] = df_master["Lokasi"]
    df_master["nama_lokasi"] = df_master["nama_lokasi"].fillna("").astype(str).str.strip()

    df_master["X"] = pd.to_numeric(df_master["X"], errors="coerce")
    df_master["Y"] = pd.to_numeric(df_master["Y"], errors="coerce")
    df_master = df_master.dropna(subset=["X", "Y"]).copy()
    df_master["Y_Visual"] = 1000 - df_master["Y"]

    if not df_items.empty and "Lokasi" in df_items.columns:
        df_items["Lokasi"] = df_items["Lokasi"].astype(str).str.strip()
        if "Nama_Barang" not in df_items.columns:
            df_items["Nama_Barang"] = ""
        df_items["Nama_Barang"] = df_items["Nama_Barang"].fillna("").astype(str).str.strip()

        kat_series = (
            df_items["Kategori"].fillna("").astype(str).str.upper()
            if "Kategori" in df_items.columns
            else pd.Series("", index=df_items.index)
        )
        df_items["Weight"] = 0
        df_items.loc[kat_series.str.contains("FAST", na=False), "Weight"] = 1
        df_items.loc[kat_series.str.contains("SLOW", na=False), "Weight"] = -1

        rak_resume = (
            df_items.groupby("Lokasi", as_index=False)
            .agg(Total_Barang=("Nama_Barang", "count"), Speed_Score=("Weight", "mean"))
        )
        df_full = pd.merge(df_master, rak_resume, on="Lokasi", how="left")
        df_items_full = pd.merge(
            df_items,
            df_master[["Lokasi", "Lantai"]].drop_duplicates(),
            on="Lokasi",
            how="inner",
        )
    else:
        df_full = df_master.copy()
        df_full["Total_Barang"] = 0
        df_full["Speed_Score"] = 0.0
        df_items_full = pd.DataFrame(columns=["Lokasi", "Nama_Barang", "Lantai"])

    if not df_stat_lok.empty and "Lokasi" in df_stat_lok.columns:
        df_stat_lok["Lokasi"] = df_stat_lok["Lokasi"].astype(str).str.strip()
        if "STATUS" not in df_stat_lok.columns:
            df_stat_lok["STATUS"] = "BELUM"
        df_stat_lok["STATUS"] = df_stat_lok["STATUS"].fillna("BELUM").astype(str).str.strip().str.upper()
    else:
        df_stat_lok = pd.DataFrame(columns=["Lokasi", "STATUS"])

    if not df_peta.empty and "Lantai" in df_peta.columns:
        df_peta["Lantai"] = df_peta["Lantai"].astype(str).str.strip()

    if not df_so_raw.empty and "Lokasi" in df_so_raw.columns:
        df_so_raw["Lokasi"] = df_so_raw["Lokasi"].astype(str).str.strip()

    return df_full, df_peta, df_stat_lok, df_items, df_so_raw, df_items_full


try:
    df_full, df_peta, df_stat_lok, df_items, df_so_raw, df_items_full = load_data_pro()
except Exception as e:
    st.error(f"Gagal Sinkronisasi Data: {e}")
    st.exception(e)
    st.stop()

# --- 3. FILTER & SEARCH SIDEBAR ---
st.sidebar.header("⚙️ Filter & Navigasi")

list_lantai = sorted(df_full["Lantai"].dropna().unique().tolist())
sel_lantai = st.sidebar.selectbox("Pilih Lantai", options=list_lantai)

list_nama_lok = sorted(
    df_full.loc[df_full["Lantai"] == sel_lantai, "nama_lokasi"]
    .replace("", pd.NA).dropna().unique().tolist()
)
sel_nama_lok = st.sidebar.multiselect("Filter Nama Lokasi", options=list_nama_lok)

list_status = sorted(df_stat_lok["STATUS"].dropna().unique().tolist()) if "STATUS" in df_stat_lok.columns else []
sel_status = st.sidebar.multiselect("Filter Status SO", options=list_status)

# --- 3B. SEARCH (TEXT + DATALIST AUTO-SUGGEST + DROPDOWN) ---
barang_opts = (
    df_items_full["Nama_Barang"].replace("", pd.NA).dropna().unique().tolist()
    if "Nama_Barang" in df_items_full.columns else []
)
lokasi_opts = df_full["Lokasi"].dropna().unique().tolist()
list_suggest = sorted(set(barang_opts + lokasi_opts))

if "search_query_text" not in st.session_state:
    st.session_state.search_query_text = ""

if "search_dropdown_pick" not in st.session_state:
    st.session_state.search_dropdown_pick = ""


def _sync_from_dropdown():
    picked = st.session_state.get("search_dropdown_pick", "")
    if picked:
        st.session_state.search_query_text = picked


def _clear_search():
    st.session_state.search_query_text = ""
    st.session_state.search_dropdown_pick = ""


def _apply_suggestion(item: str):
    st.session_state.search_query_text = item
    st.session_state.search_dropdown_pick = item


col_txt, col_dd, col_clr = st.columns([2.2, 1.5, 0.4])

with col_txt:
    datalist_options = "".join(
        f'<option value="{str(item).replace(chr(34), "&quot;")}"></option>'
        for item in list_suggest[:1500]
    )
    st.markdown(
        f'<datalist id="konoha-suggest">{datalist_options}</datalist>'
        '<script>'
        '(function(){'
        '  const doc = window.parent.document;'
        '  const inputs = doc.querySelectorAll("input[aria-label=\'🔍 Cari Barang / Rak\']");'
        '  inputs.forEach(inp => inp.setAttribute("list", "konoha-suggest"));'
        '})();'
        '</script>',
        unsafe_allow_html=True,
    )
    typed_q = st.text_input(
        "🔍 Cari Barang / Rak",
        key="search_query_text",
        placeholder="Ketik nama barang atau kode rak...",
    )

with col_dd:
    st.selectbox(
        "Daftar Cepat",
        options=[""] + list_suggest,
        key="search_dropdown_pick",
        on_change=_sync_from_dropdown,
        format_func=lambda x: "Pilih dari daftar..." if x == "" else x,
    )

with col_clr:
    st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
    st.button("✕", on_click=_clear_search, help="Hapus pencarian")

q_clean = typed_q.strip()
if len(q_clean) >= 2:
    matches_suggest = [s for s in list_suggest if q_clean.lower() in s.lower()][:6]
    if matches_suggest:
        st.caption("Saran cocok (klik untuk pakai):")
        s_cols = st.columns(len(matches_suggest))
        for idx, s_item in enumerate(matches_suggest):
            label = s_item[:28] + ("…" if len(s_item) > 28 else "")
            s_cols[idx].button(
                label,
                key=f"sug_{idx}",
                on_click=_apply_suggestion,
                args=(s_item,),
            )

search_q = q_clean.upper()

menu = st.radio("Mode:", ["📦 STOK OPNAME", "🔥 HEATMAP"], horizontal=True)

# --- 4. DATA FILTERING ---
stat_dedup = (
    df_stat_lok[["Lokasi", "STATUS"]].drop_duplicates(subset=["Lokasi"])
    if not df_stat_lok.empty else pd.DataFrame(columns=["Lokasi", "STATUS"])
)
viz_df_base = pd.merge(df_full, stat_dedup, on="Lokasi", how="left")
viz_df_base["STATUS"] = viz_df_base["STATUS"].fillna("BELUM")

mask = (viz_df_base["Lantai"] == sel_lantai)
if sel_nama_lok:
    mask &= viz_df_base["nama_lokasi"].isin(sel_nama_lok)
if sel_status:
    mask &= viz_df_base["STATUS"].isin(sel_status)
filtered_viz = viz_df_base[mask].copy()

h_locations = []
if search_q != "" and not df_items_full.empty:
    match = df_items_full[
        df_items_full["Nama_Barang"].str.contains(search_q, na=False, case=False, regex=False)
        | df_items_full["Lokasi"].str.contains(search_q, na=False, case=False, regex=False)
    ]
    h_locations = match["Lokasi"].unique().tolist()

# --- 5. VISUALIZATION ---
fig = go.Figure()
if menu == "📦 STOK OPNAME":
    colors = {"DONE": "#28a745", "ON PROGRESS": "#ffc107", "PENDING": "#dc3545", "BELUM": "#6c757d"}
    for status, color in colors.items():
        sub = filtered_viz[filtered_viz["STATUS"] == status]
        if sub.empty:
            continue
        fig.add_trace(go.Scatter(
            x=sub["X"], y=sub["Y_Visual"], mode="markers+text", name=status,
            text=sub["Lokasi"] if not h_locations else "",
            marker=dict(size=12, color=color, line=dict(width=1, color="white")),
            customdata=sub["Lokasi"],
            hovertemplate="<b>Rak: %{customdata}</b><extra></extra>"
        ))
else:
    sizes = (pd.to_numeric(filtered_viz["Total_Barang"], errors="coerce").fillna(0) * 5).clip(lower=8)
    fig.add_trace(go.Scatter(
        x=filtered_viz["X"], y=filtered_viz["Y_Visual"], mode="markers+text",
        text=filtered_viz["Lokasi"],
        marker=dict(
            size=sizes, sizemode="area",
            color=pd.to_numeric(filtered_viz["Speed_Score"], errors="coerce").fillna(0),
            colorscale="RdBu_r"
        ),
        customdata=filtered_viz["Lokasi"],
        hovertemplate="<b>Rak: %{customdata}</b><extra></extra>"
    ))

if h_locations:
    h_df = viz_df_base[viz_df_base["Lokasi"].isin(h_locations) & (viz_df_base["Lantai"] == sel_lantai)]
    if not h_df.empty:
        fig.add_trace(go.Scatter(
            x=h_df["X"], y=h_df["Y_Visual"], mode="markers",
            marker=dict(size=35, color="rgba(255, 0, 0, 0.2)", line=dict(width=4, color="#FF0000")),
            name="Target", hoverinfo="skip"
        ))

bg_url = ""
if not df_peta.empty and "URL_PETA" in df_peta.columns:
    map_row = df_peta[df_peta["Lantai"] == sel_lantai]
    if not map_row.empty:
        bg_url = _extract_drive_id(map_row["URL_PETA"].iloc[0])

layout_images = []
if bg_url:
    layout_images.append(dict(
        source=bg_url, xref="x", yref="y", x=0, y=1000,
        sizex=1000, sizey=1000, sizing="stretch", opacity=0.6, layer="below"
    ))

fig.update_layout(
    images=layout_images,
    xaxis=dict(range=[0, 1000], visible=False),
    yaxis=dict(range=[0, 1000], visible=False),
    height=600, margin=dict(l=0, r=0, t=0, b=0), showlegend=False
)

# --- 6. RENDER MAP & LEGEND ---
st.markdown('<div class="map-container">', unsafe_allow_html=True)
st.markdown('<div class="map-col">', unsafe_allow_html=True)
selected_points = st.plotly_chart(fig, use_container_width=True, on_select="rerun", config={"displayModeBar": False})
st.markdown('</div>', unsafe_allow_html=True)

st.markdown('<div class="legend-col">', unsafe_allow_html=True)
st.markdown('<h3 style="margin-top:0;">🏷️ Status</h3>', unsafe_allow_html=True)
for s, c in {"DONE": "#28a745", "ON PROGRESS": "#ffc107", "PENDING": "#dc3545", "BELUM": "#6c757d"}.items():
    st.markdown(
        f'<div style="display:flex; align-items:center; margin-bottom:8px;">'
        f'<div style="width:14px; height:14px; background:{c}; border-radius:50%; margin-right:12px;"></div>'
        f'<b>{s}</b></div>',
        unsafe_allow_html=True
    )
st.markdown('</div></div>', unsafe_allow_html=True)

# --- 7. DETAIL TABEL & FOTO ---
clicked_lokasi = None
if selected_points and "selection" in selected_points and "points" in selected_points["selection"]:
    points = selected_points["selection"]["points"]
    if points:
        clicked_lokasi = points[0].get("customdata")

if clicked_lokasi:
    st.markdown(f"## 📄 Detail: {clicked_lokasi}")

    lokasi_info = df_full[df_full["Lokasi"] == clicked_lokasi]
    if not lokasi_info.empty:
        row_data = lokasi_info.iloc[0]
        foto_url = _extract_drive_id(row_data.get("FOTO_RAK"))
        if foto_url:
            st.image(foto_url, caption=f"Foto Kondisi Rak {clicked_lokasi}", use_container_width=True)

    if menu == "🔥 HEATMAP":
        cols_avail = [c for c in ["Nama_Barang", "Kategori", "Satuan"] if c in df_items.columns]
        detail = df_items[df_items["Lokasi"] == clicked_lokasi][cols_avail]
        st.dataframe(detail, use_container_width=True, hide_index=True)
    else:
        so_filtered = df_so_raw[df_so_raw["Lokasi"] == clicked_lokasi].copy() if not df_so_raw.empty else pd.DataFrame()
        if not so_filtered.empty:
            cols_u = {str(c).upper(): c for c in so_filtered.columns}
            p_col = next((cols_u[k] for k in ["NAMA_PETUGAS", "PETUGAS"] if k in cols_u), None)
            if p_col:
                list_p = so_filtered[p_col].dropna().astype(str).unique().tolist()
                st.info(f"👤 **Petugas:** {', '.join(list_p) if list_p else '-'}")

            q_teori = next((cols_u[k] for k in ["QTYTEORI", "QTY TEORI", "TEORI"] if k in cols_u), None)
            j_hitung = next((cols_u[k] for k in ["JENIS_PENGHITUNG", "JENIS PENGHITUNG", "JENIS"] if k in cols_u), None)
            q_fisik = next((cols_u[k] for k in ["QTYFISIK", "QTY FISIK", "FISIK"] if k in cols_u), None)
            q_selisih = next((cols_u[k] for k in ["QTYSELISIH", "QTY SELISIH", "SELISIH"] if k in cols_u), None)

            if all([q_teori, j_hitung, q_fisik, q_selisih]) and "Nama_Barang" in so_filtered.columns:
                so_filtered = so_filtered.rename(columns={
                    q_teori: "QTYTEORI",
                    j_hitung: "JENIS_PENGHITUNG",
                    q_fisik: "QTYFISIK",
                    q_selisih: "QTYSELISIH",
                })
                for num_col in ["QTYTEORI", "QTYFISIK", "QTYSELISIH"]:
                    so_filtered[num_col] = pd.to_numeric(so_filtered[num_col], errors="coerce").fillna(0)

                pivot_so = so_filtered.pivot_table(
                    index=["Nama_Barang", "QTYTEORI"],
                    columns="JENIS_PENGHITUNG",
                    values=["QTYFISIK", "QTYSELISIH"],
                    aggfunc="sum",
                    fill_value=0,
                ).reset_index()
                pivot_so.columns = [f"{col[0]}_{col[1]}".strip("_") for col in pivot_so.columns.values]
                st.dataframe(pivot_so, use_container_width=True, hide_index=True)
            else:
                st.dataframe(so_filtered, use_container_width=True, hide_index=True)
        else:
            st.warning("Belum ada data scan.")
else:
    st.info("💡 Klik lokasi pada peta untuk melihat foto dan detail.")
