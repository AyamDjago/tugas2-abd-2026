"""Dashboard audit tarif dan durasi rute taksi kuning NYC."""

from __future__ import annotations

from datetime import date
from typing import Optional

import duckdb
import plotly.express as px
import plotly.graph_objects as go
import polars as pl
import streamlit as st
from src.data import siapkan_duckdb

from src.queries import (
    JenisHari,
    MetrikTarif,
    deteksi_anomali_iqr_polars,
    hitung_moving_average_polars,
    query_agregasi_per_jam,
    query_daftar_zona,
    query_median_global,
    query_peringkat_selisih_rute,
    query_ringkasan_kualitas,
    query_rute_taksi,
    query_tren_harian_rute,
)
from src.utils import format_usd

st.set_page_config(
    page_title="Audit Taksi NYC",
    page_icon="🚕",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def get_duckdb_connection() -> duckdb.DuckDBPyConnection:
    """Sediakan satu koneksi DuckDB untuk aplikasi Streamlit."""
    con = duckdb.connect(database=":memory:")
    con.execute("SET memory_limit='256MB';")
    siapkan_duckdb(con)
    return con


@st.cache_data(ttl=3600, max_entries=32, show_spinner=False)
def cached_zone_options(_con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    return query_daftar_zona(_con)


@st.cache_data(ttl=3600, max_entries=64, show_spinner=False)
def cached_route_summary(
    _con: duckdb.DuckDBPyConnection,
    zona_asal: Optional[int],
    zona_tujuan: Optional[int],
    jenis_hari: Optional[JenisHari],
    metrik_tarif: MetrikTarif,
) -> pl.DataFrame:
    return query_rute_taksi(
        _con,
        zona_asal=[zona_asal] if zona_asal is not None else None,
        zona_tujuan=[zona_tujuan] if zona_tujuan is not None else None,
        jenis_hari=[jenis_hari] if jenis_hari is not None else None,
        metrik_tarif=metrik_tarif,
    )


@st.cache_data(ttl=3600, max_entries=64, show_spinner=False)
def cached_route_ranking(
    _con: duckdb.DuckDBPyConnection,
    zona_asal: Optional[int],
    zona_tujuan: Optional[int],
    jenis_hari: Optional[JenisHari],
    metrik_tarif: MetrikTarif,
) -> pl.DataFrame:
    return query_peringkat_selisih_rute(
        _con,
        zona_asal=[zona_asal] if zona_asal is not None else None,
        zona_tujuan=[zona_tujuan] if zona_tujuan is not None else None,
        jenis_hari=[jenis_hari] if jenis_hari is not None else None,
        metrik_tarif=metrik_tarif,
        min_per_kelompok=30,
        limit=100,
    )


@st.cache_data(ttl=3600, max_entries=32, show_spinner=False)
def cached_hourly_summary(
    _con: duckdb.DuckDBPyConnection,
    jenis_hari: Optional[JenisHari],
    metrik_tarif: MetrikTarif,
) -> pl.DataFrame:
    return query_agregasi_per_jam(
        _con,
        jenis_hari=[jenis_hari] if jenis_hari is not None else None,
        metrik_tarif=metrik_tarif,
    )


@st.cache_data(ttl=3600, max_entries=64, show_spinner=False)
def cached_daily_route_trend(
    _con: duckdb.DuckDBPyConnection,
    zona_asal: int,
    zona_tujuan: int,
    jenis_hari: Optional[JenisHari],
    metrik_tarif: MetrikTarif,
) -> pl.DataFrame:
    return query_tren_harian_rute(
        _con,
        zona_asal,
        zona_tujuan,
        jenis_hari=[jenis_hari] if jenis_hari is not None else None,
        metrik_tarif=metrik_tarif,
    )


@st.cache_data(ttl=3600, max_entries=1, show_spinner=False)
def cached_quality_summary(_con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    return query_ringkasan_kualitas(_con)


@st.cache_data(ttl=3600, max_entries=128, show_spinner=False)
def cached_median_global(
    _con: duckdb.DuckDBPyConnection,
    tingkat: str = "global",
    zona_asal: Optional[int] = None,
    zona_tujuan: Optional[int] = None,
    jenis_hari: Optional[JenisHari] = None,
    is_jam_padat: Optional[bool] = None,
) -> pl.DataFrame:
    return query_median_global(
        _con,
        tingkat=tingkat,
        zona_asal=zona_asal,
        zona_tujuan=zona_tujuan,
        jenis_hari=jenis_hari,
        is_jam_padat=is_jam_padat,
    )


def _format_zone_label(row: dict[str, object]) -> str:
    return f"{row['borough']} · {row['zona']} (ID {row['zona_id']})"


def _route_boxplot(
    route_rows: pl.DataFrame,
    metric: MetrikTarif,
) -> tuple[go.Figure, go.Figure]:
    duration_figure = go.Figure()
    fare_figure = go.Figure()
    for row in route_rows.to_dicts():
        hari_label = "Hari kerja" if row["jenis_hari"] == "hari_kerja" else "Akhir pekan"
        label_kelompok = f"{hari_label} · {'Padat' if row['is_jam_padat'] else 'Lengang'}"
        duration_figure.add_trace(
            go.Box(
                x=[label_kelompok],
                name=label_kelompok,
                q1=[float(row["durasi_p25"])],
                median=[float(row["median_durasi_menit"])],
                q3=[float(row["durasi_p75"])],
                lowerfence=[float(row["durasi_p10"])],
                upperfence=[float(row["durasi_p90"])],
                boxpoints=False,
            )
        )
        if metric == "fare_amount":
            fare_figure.add_trace(
                go.Box(
                    x=[label_kelompok],
                    name=label_kelompok,
                    q1=[float(row["fare_p25"])],
                    median=[float(row["median_tarif"])],
                    q3=[float(row["fare_p75"])],
                    lowerfence=[float(row["fare_p10"])],
                    upperfence=[float(row["fare_p90"])],
                    boxpoints=False,
                )
            )

    duration_figure.update_layout(
        title="Distribusi durasi rute terpilih (P10–P90)",
        xaxis_title="Kelompok waktu",
        yaxis_title="Menit",
        template="plotly_white",
        showlegend=False,
    )
    fare_figure.update_layout(
        title="Distribusi tarif argo rute terpilih (P10–P90)",
        xaxis_title="Kelompok waktu",
        yaxis_title="USD",
        template="plotly_white",
        showlegend=False,
    )
    return duration_figure, fare_figure


st.title("Audit Tarif dan Durasi Rute Taksi NYC")
st.caption("Perjalanan taksi kuning · Januari 2026 · median dari data agregat tervalidasi")

con = get_duckdb_connection()
zones = cached_zone_options(con).to_dicts()
zone_labels = {"Semua zona": None}
zone_labels.update({_format_zone_label(row): int(row["zona_id"]) for row in zones})

with st.sidebar:
    st.header("Filter Audit")
    with st.form("form_filter"):
        origin_label = st.selectbox("Zona asal", list(zone_labels), index=0)
        destination_label = st.selectbox("Zona tujuan", list(zone_labels), index=0)
        day_label = st.selectbox("Jenis hari", ["Semua", "Hari kerja", "Akhir pekan"])
        metric_label = st.radio(
            "Metrik tarif",
            ["Tarif argo", "Total dibayar"],
            horizontal=True,
        )
        st.form_submit_button("Terapkan Filter", type="primary", use_container_width=True)
    st.caption(
        "Tip: Pilih Zona asal, Zona tujuan, dan Jenis hari spesifik lalu tekan "
        "**Terapkan Filter** untuk melihat KPI median rute pada jam padat."
    )

origin_id = zone_labels[origin_label]
destination_id = zone_labels[destination_label]
day_type: Optional[JenisHari] = {
    "Semua": None,
    "Hari kerja": "hari_kerja",
    "Akhir pekan": "akhir_pekan",
}[day_label]
metric: MetrikTarif = "fare_amount" if metric_label == "Tarif argo" else "total_amount"

with st.spinner("Membaca ringkasan perjalanan Januari..."):
    route_rows = cached_route_summary(
        con, origin_id, destination_id, day_type, metric
    )
    global_rows = cached_median_global(con, "global")
    quality = cached_quality_summary(con).row(0, named=True)

global_row = global_rows.row(0, named=True) if global_rows.height else None
valid_trip_count = int(global_row["jumlah_perjalanan"]) if global_row else 0
fare_col_global = "median_tarif" if metric == "fare_amount" else "median_total"

selected_route_rows = pl.DataFrame()
if origin_id is not None and destination_id is not None:
    selected_route_rows = route_rows.filter(
        (pl.col("zona_asal_id") == origin_id)
        & (pl.col("zona_tujuan_id") == destination_id)
    )

kpi_fare_label = f"Median {metric_label.lower()}"
kpi_duration_label = "Median durasi"
kpi_fare_value = "Tidak ada data"
kpi_duration_value = "Tidak ada data"
kpi_fare_help = "Median tarif dari agregat tervalidasi Januari 2026."
kpi_duration_help = (
    "Median waktu tempuh (menit) dari agregat tervalidasi Januari 2026."
)
fare_delta: Optional[float] = None
duration_delta: Optional[float] = None

if origin_id is None and destination_id is None:
    if day_type is None:
        if global_row is not None:
            kpi_fare_label = f"Median {metric_label.lower()} (global)"
            kpi_duration_label = "Median durasi (global)"
            kpi_fare_value = format_usd(float(global_row[fare_col_global]))
            kpi_duration_value = (
                f"{float(global_row['median_durasi_menit']):.1f} mnt"
            )
            kpi_fare_help = (
                "Median seluruh perjalanan valid Januari 2026 di semua zona NYC "
                "(tingkat 'global')."
            )
            kpi_duration_help = (
                "Median durasi seluruh perjalanan valid Januari 2026 di semua zona NYC "
                "(tingkat 'global')."
            )
    else:
        padat_global = cached_median_global(
            con,
            tingkat="global_jenis_hari_padat",
            jenis_hari=day_type,
            is_jam_padat=True,
        )
        lengang_global = cached_median_global(
            con,
            tingkat="global_jenis_hari_padat",
            jenis_hari=day_type,
            is_jam_padat=False,
        )
        if padat_global.height:
            row_padat = padat_global.row(0, named=True)
            kpi_fare_label = f"Median {metric_label.lower()} (jam padat)"
            kpi_duration_label = "Median durasi (jam padat)"
            kpi_fare_value = format_usd(float(row_padat[fare_col_global]))
            kpi_duration_value = (
                f"{float(row_padat['median_durasi_menit']):.1f} mnt"
            )
            kpi_fare_help = (
                f"Median seluruh zona NYC pada jam padat ({day_label.lower()}), "
                "dibandingkan terhadap jam lengang (tingkat 'global_jenis_hari_padat')."
            )
            kpi_duration_help = (
                f"Median durasi seluruh zona NYC pada jam padat ({day_label.lower()}), "
                "dibandingkan terhadap jam lengang (tingkat 'global_jenis_hari_padat')."
            )
            if lengang_global.height:
                row_lengang = lengang_global.row(0, named=True)
                fare_delta = float(row_padat[fare_col_global]) - float(
                    row_lengang[fare_col_global]
                )
                duration_delta = float(row_padat["median_durasi_menit"]) - float(
                    row_lengang["median_durasi_menit"]
                )
        else:
            day_global = cached_median_global(
                con, tingkat="global_jenis_hari", jenis_hari=day_type
            )
            if day_global.height:
                row_day = day_global.row(0, named=True)
                kpi_fare_label = (
                    f"Median {metric_label.lower()} ({day_label.lower()})"
                )
                kpi_duration_label = f"Median durasi ({day_label.lower()})"
                kpi_fare_value = format_usd(float(row_day[fare_col_global]))
                kpi_duration_value = (
                    f"{float(row_day['median_durasi_menit']):.1f} mnt"
                )
elif origin_id is not None and destination_id is not None:
    if day_type is None:
        route_global = cached_median_global(
            con,
            tingkat="rute",
            zona_asal=origin_id,
            zona_tujuan=destination_id,
        )
        if route_global.height:
            row_rute = route_global.row(0, named=True)
            kpi_fare_label = f"Median {metric_label.lower()} (rute)"
            kpi_duration_label = "Median durasi (rute)"
            kpi_fare_value = format_usd(float(row_rute[fare_col_global]))
            kpi_duration_value = (
                f"{float(row_rute['median_durasi_menit']):.1f} mnt"
            )
            kpi_fare_help = (
                "Median seluruh perjalanan valid rute terpilih sepanjang Januari 2026 "
                "(gabungan hari kerja dan akhir pekan, tingkat 'rute')."
            )
            kpi_duration_help = (
                "Median durasi seluruh perjalanan valid rute terpilih sepanjang Januari 2026 "
                "(gabungan hari kerja dan akhir pekan, tingkat 'rute')."
            )
    else:
        matches = (
            selected_route_rows.filter(pl.col("is_jam_padat"))
            if selected_route_rows.height
            else pl.DataFrame()
        )
        quiet_matches = (
            selected_route_rows.filter(~pl.col("is_jam_padat"))
            if selected_route_rows.height
            else pl.DataFrame()
        )
        if matches.height:
            busy_row = matches.row(0, named=True)
            kpi_fare_label = f"Median {metric_label.lower()} (jam padat)"
            kpi_duration_label = "Median durasi (jam padat)"
            kpi_fare_value = format_usd(float(busy_row["median_tarif"]))
            kpi_duration_value = (
                f"{float(busy_row['median_durasi_menit']):.1f} mnt"
            )
            kpi_fare_help = (
                f"Median tarif rute terpilih pada jam padat ({day_label.lower()}), "
                "dibandingkan terhadap jam lengang."
            )
            kpi_duration_help = (
                f"Median waktu tempuh rute terpilih pada jam padat ({day_label.lower()}), "
                "dibandingkan terhadap jam lengang."
            )
            if quiet_matches.height:
                fare_delta = float(matches["median_tarif"][0]) - float(
                    quiet_matches["median_tarif"][0]
                )
                duration_delta = float(
                    matches["median_durasi_menit"][0]
                ) - float(quiet_matches["median_durasi_menit"][0])
        else:
            route_day_global = cached_median_global(
                con,
                tingkat="rute_jenis_hari",
                zona_asal=origin_id,
                zona_tujuan=destination_id,
                jenis_hari=day_type,
            )
            if route_day_global.height:
                row_rute_hari = route_day_global.row(0, named=True)
                kpi_fare_label = (
                    f"Median {metric_label.lower()} ({day_label.lower()})"
                )
                kpi_duration_label = f"Median durasi ({day_label.lower()})"
                kpi_fare_value = format_usd(
                    float(row_rute_hari[fare_col_global])
                )
                kpi_duration_value = (
                    f"{float(row_rute_hari['median_durasi_menit']):.1f} mnt"
                )
                kpi_fare_help = (
                    f"Data jam padat tidak tersedia; menampilkan median gabungan rute "
                    f"pada {day_label.lower()} (tingkat 'rute_jenis_hari')."
                )
                kpi_duration_help = kpi_fare_help
else:
    kpi_fare_value = "Pilih pasangan"
    kpi_duration_value = "Pilih pasangan"
    kpi_fare_help = (
        "Pilih Zona asal sekaligus Zona tujuan untuk median rute, "
        "atau set keduanya ke 'Semua zona' untuk median global."
    )
    kpi_duration_help = kpi_fare_help

fare_delta_text = None
if fare_delta is not None:
    if abs(fare_delta) < 1e-9:
        fare_delta_text = "$0.00 (sama)"
    elif fare_delta > 0:
        fare_delta_text = f"+{format_usd(fare_delta)} vs lengang"
    else:
        fare_delta_text = f"-{format_usd(abs(fare_delta))} vs lengang"

duration_delta_text = None
if duration_delta is not None:
    if abs(duration_delta) < 0.05:
        duration_delta_text = "0.0 menit (sama)"
    else:
        duration_delta_text = f"{duration_delta:+.1f} menit"

kpi_trip, kpi_fare, kpi_duration, kpi_quality = st.columns(4)
kpi_trip.metric(
    "Perjalanan valid · Januari",
    f"{valid_trip_count:,}",
    border=True,
    help="Total perjalanan valid sepanjang Januari 2026. Nilai ini tidak berubah oleh filter rute.",
)
kpi_fare.metric(
    kpi_fare_label,
    kpi_fare_value,
    delta=fare_delta_text,
    delta_color="off",
    border=True,
    help=kpi_fare_help,
)
kpi_duration.metric(
    kpi_duration_label,
    kpi_duration_value,
    delta=duration_delta_text,
    delta_color="off",
    border=True,
    help=kpi_duration_help,
)
kpi_quality.metric(
    f"Data tidak valid ({float(quality['persen_tidak_valid']):.1f}%)",
    f"{int(quality['jumlah_tidak_valid']):,}",
    border=True,
    help="Jumlah dan persentase baris anomali/tidak valid yang disaring pada tahap pembersihan data Januari 2026.",
)

tab_hourly, tab_route, tab_ranking = st.tabs(
    ["Pola per jam", "Audit satu rute", "Peringkat rute"]
)

with tab_hourly:
    hourly_rows = cached_hourly_summary(con, day_type, metric)
    available_dates = sorted(hourly_rows["tanggal"].unique().to_list())
    if not available_dates:
        st.info("Tidak ada data untuk filter hari yang dipilih.")
    else:
        selected_date: date = st.selectbox(
            "Tanggal untuk profil per jam",
            available_dates,
            index=len(available_dates) - 1,
            format_func=lambda value: value.strftime("%d %b %Y"),
        )
        daily_hours = (
            hourly_rows.filter(pl.col("tanggal") == selected_date)
            .sort("jam_pickup")
            .with_columns(
                pl.when(pl.col("is_jam_padat"))
                .then(pl.lit("Jam padat"))
                .otherwise(pl.lit("Jam lengang"))
                .alias("kategori_jam")
            )
        )
        fare_trend = hitung_moving_average_polars(
            daily_hours, col_name="median_tarif", window_size=3
        )
        duration_trend = hitung_moving_average_polars(
            daily_hours, col_name="median_durasi_menit", window_size=3
        )
        speed_trend = hitung_moving_average_polars(
            daily_hours, col_name="median_kecepatan_mph", window_size=3
        )
        fare_outliers = deteksi_anomali_iqr_polars(fare_trend, col_name="median_tarif")

        peak_vol_row = daily_hours.sort("jumlah_perjalanan", descending=True).row(0, named=True)
        peak_fare_row = daily_hours.sort("median_tarif", descending=True).row(0, named=True)
        st.info(
            f"**Ringkasan {selected_date.strftime('%d %b %Y')}:** Volume tertinggi terjadi pada "
            f"**pukul {int(peak_vol_row['jam_pickup']):02d}:00** ({int(peak_vol_row['jumlah_perjalanan']):,} perjalanan), "
            f"sedangkan median {metric_label.lower()} tertinggi tercatat pada "
            f"**pukul {int(peak_fare_row['jam_pickup']):02d}:00** ({format_usd(float(peak_fare_row['median_tarif']))})."
        )

        volume_col, fare_col, duration_col, speed_col = st.columns([1, 1, 1, 1])
        with volume_col:
            fig_volume = px.bar(
                daily_hours.to_pandas(),
                x="jam_pickup",
                y="jumlah_perjalanan",
                color="kategori_jam",
                color_discrete_map={"Jam padat": "#e05a47", "Jam lengang": "#4c78a8"},
                labels={
                    "jam_pickup": "Jam penjemputan",
                    "jumlah_perjalanan": "Perjalanan",
                    "kategori_jam": "Kondisi jam",
                },
                title="Volume perjalanan",
                template="plotly_white",
            )
            st.plotly_chart(fig_volume, width="stretch")
        with fare_col:
            fare_plot = fare_outliers.to_pandas()
            fig_fare = go.Figure()
            fig_fare.add_trace(
                go.Scatter(
                    x=fare_plot["jam_pickup"],
                    y=fare_plot["median_tarif"],
                    mode="lines+markers",
                    name="Median tarif",
                    marker={
                        "color": [
                            "#d94841" if value else "#2864a5"
                            for value in fare_plot["is_outlier"]
                        ]
                    },
                )
            )
            fig_fare.add_trace(
                go.Scatter(
                    x=fare_plot["jam_pickup"],
                    y=fare_plot["ma_3"],
                    mode="lines",
                    name="Rata-rata bergerak 3 jam",
                )
            )
            fig_fare.update_layout(
                title=f"Median tarif · {metric_label.lower()}",
                xaxis_title="Jam penjemputan",
                yaxis_title="USD",
                template="plotly_white",
            )
            st.plotly_chart(fig_fare, width="stretch")
        with duration_col:
            duration_plot = duration_trend.to_pandas()
            fig_duration = go.Figure()
            fig_duration.add_trace(
                go.Scatter(
                    x=duration_plot["jam_pickup"],
                    y=duration_plot["median_durasi_menit"],
                    mode="lines+markers",
                    name="Median durasi",
                )
            )
            fig_duration.add_trace(
                go.Scatter(
                    x=duration_plot["jam_pickup"],
                    y=duration_plot["ma_3"],
                    mode="lines",
                    name="Rata-rata bergerak 3 jam",
                )
            )
            fig_duration.update_layout(
                title="Median durasi",
                xaxis_title="Jam penjemputan",
                yaxis_title="Menit",
                template="plotly_white",
            )
            st.plotly_chart(fig_duration, width="stretch")
        with speed_col:
            speed_plot = speed_trend.to_pandas()
            fig_speed = go.Figure()
            fig_speed.add_trace(
                go.Scatter(
                    x=speed_plot["jam_pickup"],
                    y=speed_plot["median_kecepatan_mph"],
                    mode="lines+markers",
                    name="Median kecepatan",
                    line={"color": "#238636"},
                )
            )
            fig_speed.add_trace(
                go.Scatter(
                    x=speed_plot["jam_pickup"],
                    y=speed_plot["ma_3"],
                    mode="lines",
                    name="Rata-rata bergerak 3 jam",
                    line={"color": "#176b2c", "dash": "dash"},
                )
            )
            fig_speed.update_layout(
                title="Median kecepatan",
                xaxis_title="Jam penjemputan",
                yaxis_title="Mil per jam",
                template="plotly_white",
            )
            st.plotly_chart(fig_speed, width="stretch")
        st.caption("Titik merah menandai median tarif di luar rentang normal IQR 1,5×.")

with tab_route:
    if origin_id is None or destination_id is None:
        st.info(
            "Pilih **Zona asal** dan **Zona tujuan** pada sidebar lalu klik **Terapkan Filter** untuk mengaudit satu rute."
        )
    else:
        if selected_route_rows.is_empty():
            st.warning("Tidak ada perjalanan valid untuk rute dan filter yang dipilih.")
        else:
            selected_route_rows = selected_route_rows.with_columns(
                pl.when(pl.col("is_jam_padat"))
                .then(pl.lit("Jam padat"))
                .otherwise(pl.lit("Jam lengang"))
                .alias("kelompok_jam"),
                pl.when(pl.col("jenis_hari") == "hari_kerja")
                .then(pl.lit("Hari kerja"))
                .otherwise(pl.lit("Akhir pekan"))
                .alias("label_hari"),
            )
            comparison = selected_route_rows.to_pandas()
            fare_chart, duration_chart = st.columns(2)
            with fare_chart:
                fig = px.bar(
                    comparison,
                    x="kelompok_jam",
                    y="median_tarif",
                    color="label_hari",
                    barmode="group",
                    labels={
                        "kelompok_jam": "Kondisi lalu lintas",
                        "median_tarif": "USD",
                        "label_hari": "Jenis hari",
                    },
                    title="Median tarif per kelompok",
                    template="plotly_white",
                )
                st.plotly_chart(fig, width="stretch")
            with duration_chart:
                fig = px.bar(
                    comparison,
                    x="kelompok_jam",
                    y="median_durasi_menit",
                    color="label_hari",
                    barmode="group",
                    labels={
                        "kelompok_jam": "Kondisi lalu lintas",
                        "median_durasi_menit": "Menit",
                        "label_hari": "Jenis hari",
                    },
                    title="Median durasi per kelompok",
                    template="plotly_white",
                )
                st.plotly_chart(fig, width="stretch")

            st.subheader("Ringkasan Statistik Rute")
            st.dataframe(
                selected_route_rows.select(
                    "label_hari",
                    "kelompok_jam",
                    "jumlah_perjalanan",
                    "median_tarif",
                    "median_durasi_menit",
                ),
                hide_index=True,
                width="stretch",
                column_config={
                    "label_hari": st.column_config.TextColumn("Jenis Hari"),
                    "kelompok_jam": st.column_config.TextColumn("Kondisi Jam"),
                    "jumlah_perjalanan": st.column_config.NumberColumn(
                        "Jumlah Perjalanan", format="%d"
                    ),
                    "median_tarif": st.column_config.NumberColumn(
                        f"Median {metric_label}", format="$%.2f"
                    ),
                    "median_durasi_menit": st.column_config.NumberColumn(
                        "Median Durasi (Menit)", format="%.1f"
                    ),
                },
            )
            csv_rute = (
                selected_route_rows.select(
                    "label_hari",
                    "kelompok_jam",
                    "jumlah_perjalanan",
                    "median_tarif",
                    "median_durasi_menit",
                )
                .write_csv()
                .encode("utf-8")
            )
            st.download_button(
                "Unduh ringkasan rute sebagai CSV",
                data=csv_rute,
                file_name=f"audit_rute_{origin_id}_ke_{destination_id}.csv",
                mime="text/csv",
            )

            temuan_lines = []
            for kode_hari, nama_hari in [
                ("hari_kerja", "Hari kerja"),
                ("akhir_pekan", "Akhir pekan"),
            ]:
                hari_rows = selected_route_rows.filter(
                    pl.col("jenis_hari") == kode_hari
                )
                padat = hari_rows.filter(pl.col("is_jam_padat"))
                lengang = hari_rows.filter(~pl.col("is_jam_padat"))
                if not padat.is_empty() and not lengang.is_empty():
                    med_padat = float(padat["median_tarif"][0])
                    med_lengang = float(lengang["median_tarif"][0])
                    selisih_tarif = med_padat - med_lengang
                    dur_padat = float(padat["median_durasi_menit"][0])
                    dur_lengang = float(lengang["median_durasi_menit"][0])
                    selisih_durasi = dur_padat - dur_lengang
                    if abs(selisih_tarif) < 1e-9:
                        teks_tarif = f"**sama** ({format_usd(med_padat)})"
                    else:
                        arah_tarif = (
                            "lebih mahal" if selisih_tarif > 0 else "lebih murah"
                        )
                        teks_tarif = (
                            f"**{format_usd(abs(selisih_tarif))} {arah_tarif}** "
                            f"({format_usd(med_padat)} vs {format_usd(med_lengang)})"
                        )
                    temuan_lines.append(
                        f"- **{nama_hari}:** Median {metric_label.lower()} jam padat {teks_tarif} "
                        f"dengan selisih durasi **{selisih_durasi:+.1f} menit** dibandingkan jam lengang."
                    )
            if temuan_lines:
                st.info("**Temuan Audit Rute:**\n" + "\n".join(temuan_lines))
            duration_box, fare_box = _route_boxplot(selected_route_rows, metric)
            box_columns = st.columns(2)
            box_columns[0].plotly_chart(duration_box, width="stretch")
            if metric == "fare_amount":
                box_columns[1].plotly_chart(fare_box, width="stretch")
            else:
                box_columns[1].info(
                    "Agregat menyediakan persentil tarif argo dan durasi. "
                    "Persentil total dibayar tidak tersedia."
                )

            with st.expander("Tren harian untuk rute ini"):
                daily_route = cached_daily_route_trend(
                    con, origin_id, destination_id, day_type, metric
                )
                if daily_route.is_empty():
                    st.info("Tidak ada tren harian untuk kombinasi ini.")
                else:
                    daily_chart = daily_route.with_columns(
                        pl.when(pl.col("is_jam_padat"))
                        .then(pl.lit("Jam padat"))
                        .otherwise(pl.lit("Jam lengang"))
                        .alias("kelompok_jam")
                    ).to_pandas()
                    fare_trend_col, duration_trend_col = st.columns(2)
                    with fare_trend_col:
                        fig = px.line(
                            daily_chart,
                            x="tanggal",
                            y="median_tarif",
                            color="kelompok_jam",
                            markers=True,
                            title=f"Median {metric_label.lower()} per hari",
                            labels={"median_tarif": "USD", "kelompok_jam": "Kondisi jam"},
                            template="plotly_white",
                        )
                        st.plotly_chart(fig, width="stretch")
                    with duration_trend_col:
                        fig = px.line(
                            daily_chart,
                            x="tanggal",
                            y="median_durasi_menit",
                            color="kelompok_jam",
                            markers=True,
                            title="Median durasi per hari",
                            labels={
                                "median_durasi_menit": "Menit",
                                "kelompok_jam": "Kondisi jam",
                            },
                            template="plotly_white",
                        )
                        st.plotly_chart(fig, width="stretch")

with tab_ranking:
    ranking_rows = cached_route_ranking(
        con, origin_id, destination_id, day_type, metric
    )
    if ranking_rows.is_empty():
        st.info("Belum ada rute yang memenuhi minimum 30 perjalanan pada kedua kelompok.")
    else:
        top10_pd = (
            ranking_rows.head(10)
            .with_columns(
                pl.format(
                    "{} → {} ({})",
                    pl.col("zona_asal"),
                    pl.col("zona_tujuan"),
                    pl.when(pl.col("jenis_hari") == "hari_kerja")
                    .then(pl.lit("Kerja"))
                    .otherwise(pl.lit("Akhir pekan")),
                ).alias("rute_label")
            )
            .to_pandas()
        )
        fig_rank = go.Figure()
        fig_rank.add_trace(
            go.Bar(
                y=top10_pd["rute_label"],
                x=top10_pd["median_tarif_jam_padat"],
                name="Jam padat",
                orientation="h",
                marker_color="#e05a47",
            )
        )
        fig_rank.add_trace(
            go.Bar(
                y=top10_pd["rute_label"],
                x=top10_pd["median_tarif_jam_lengang"],
                name="Jam lengang",
                orientation="h",
                marker_color="#4c78a8",
            )
        )
        fig_rank.update_layout(
            title=f"Top 10 Rute dengan Selisih Median {metric_label} Terbesar (Padat vs Lengang)",
            xaxis_title="USD",
            yaxis_title="",
            yaxis={"autorange": "reversed"},
            barmode="group",
            template="plotly_white",
            height=420,
        )
        top1 = top10_pd.iloc[0]
        selisih_top1 = abs(
            float(top1["median_tarif_jam_padat"]) - float(top1["median_tarif_jam_lengang"])
        )
        st.info(
            f"**Selisih Tertinggi:** Rute **{top1['rute_label']}** mencatat perbedaan median "
            f"{metric_label.lower()} terbesar sebesar **{format_usd(selisih_top1)}** "
            f"({format_usd(float(top1['median_tarif_jam_padat']))} saat padat vs "
            f"{format_usd(float(top1['median_tarif_jam_lengang']))} saat lengang)."
        )
        st.plotly_chart(fig_rank, width="stretch")

        st.caption(
            "Rute diurutkan menurut selisih absolut median tarif. Setiap kelompok memiliki minimal 30 perjalanan."
        )
        page_size = 10
        page_count = (ranking_rows.height + page_size - 1) // page_size
        page_number = st.number_input(
            "Halaman peringkat",
            min_value=1,
            max_value=page_count,
            value=1,
            step=1,
            key="ranking_page",
        )
        page_rows = ranking_rows.slice((int(page_number) - 1) * page_size, page_size)
        st.caption(
            f"Menampilkan {page_rows.height} dari {ranking_rows.height} rute · "
            f"halaman {int(page_number)} dari {page_count}."
        )
        st.dataframe(
            page_rows,
            hide_index=True,
            width="stretch",
            column_config={
                "zona_asal_id": st.column_config.NumberColumn("ID Asal", format="%d"),
                "borough_asal": st.column_config.TextColumn("Borough Asal"),
                "zona_asal": st.column_config.TextColumn("Zona Asal"),
                "zona_tujuan_id": st.column_config.NumberColumn("ID Tujuan", format="%d"),
                "borough_tujuan": st.column_config.TextColumn("Borough Tujuan"),
                "zona_tujuan": st.column_config.TextColumn("Zona Tujuan"),
                "jenis_hari": st.column_config.TextColumn("Jenis Hari"),
                "n_jam_padat": st.column_config.NumberColumn("Trip Padat", format="%d"),
                "n_jam_lengang": st.column_config.NumberColumn("Trip Lengang", format="%d"),
                "median_tarif_jam_padat": st.column_config.NumberColumn("Tarif Padat", format="$%.2f"),
                "median_tarif_jam_lengang": st.column_config.NumberColumn("Tarif Lengang", format="$%.2f"),
            },
        )
        st.download_button(
            "Unduh peringkat sebagai CSV",
            data=ranking_rows.write_csv().encode("utf-8"),
            file_name="peringkat_rute_taksi_januari_2026.csv",
            mime="text/csv",
        )
