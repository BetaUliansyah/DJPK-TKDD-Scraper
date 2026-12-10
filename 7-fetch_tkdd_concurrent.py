"""Fetch TKDD targets concurrently and resume from the persistent target CSV."""

import argparse
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup


BASE_DIR = Path(__file__).resolve().parent
TARGET_FILE = BASE_DIR / "daftar_target_fetch_tkdd.csv"
OUTPUT_PREFIX = "data-tkdd-"
REQUEST_TIMEOUT_SECONDS = 45
RETRY_DELAY_SECONDS = 60
DEFAULT_WORKERS = 10
THREAD_LOCAL = threading.local()


def save_targets(targets):
    temp_file = TARGET_FILE.with_suffix(TARGET_FILE.suffix + ".tmp")
    targets.to_csv(temp_file, index=False)
    os.replace(temp_file, TARGET_FILE)


def get_session():
    if not hasattr(THREAD_LOCAL, "session"):
        THREAD_LOCAL.session = requests.Session()
    return THREAD_LOCAL.session


def clean_number(text):
    value = text.strip().replace(" M", "").replace("\xa0", "")
    if value in {"", "-", "—"}:
        return ""
    return value.replace(".", "").replace(",", ".")


def read_output_keys(output_file):
    if not output_file.exists() or output_file.stat().st_size <= 1:
        return set()
    try:
        existing = pd.read_csv(
            output_file,
            usecols=["kode_provinsi", "kode_pemda"],
            dtype=str,
        )
    except (pd.errors.EmptyDataError, ValueError):
        return set()
    return set(zip(existing["kode_provinsi"], existing["kode_pemda"]))


def append_output_row(output_file, row):
    frame = pd.DataFrame([row])
    if not output_file.exists() or output_file.stat().st_size <= 1:
        frame.to_csv(output_file, index=False)
    else:
        try:
            pd.read_csv(output_file, nrows=0)
        except pd.errors.EmptyDataError:
            frame.to_csv(output_file, index=False)
        else:
            frame.to_csv(output_file, mode="a", header=False, index=False)


def scrape_target(target, account_columns):
    response = get_session().get(
        "https://djpk.kemenkeu.go.id/portal/data/tkdd",
        params={
            "tahun": target["tahun"],
            "provinsi": target["kode_provinsi"],
            "pemda": target["kode_pemda"],
        },
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    table = soup.find("div", {"id": "tbl_data"})
    if table is None:
        raise ValueError("Tabel TKDD tidak ditemukan; halaman mungkin maintenance atau respons berubah")

    account_names = {
        column[: -len(" (Anggaran)")]
        for column in account_columns
        if column.endswith(" (Anggaran)")
    }
    values = {column: "" for column in account_columns}
    for row in table.find_all("tr"):
        cells = row.find_all("td")
        texts = [re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip() for cell in cells]
        for position, label in enumerate(texts[:-2]):
            if label in account_names:
                values[label + " (Anggaran)"] = clean_number(texts[position + 1])
                values[label + " (Realisasi)"] = clean_number(texts[position + 2])

    return {
        "tahun": target["tahun"],
        "kode_provinsi": target["kode_provinsi"],
        "kode_pemda": target["kode_pemda"],
        "nama_provinsi": target["nama_provinsi"],
        "nama_pemda": target["nama_pemda"],
        **values,
    }


def fetch_until_success(index, target, account_columns):
    while True:
        try:
            row = scrape_target(target, account_columns)
            return index, target, row
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            delay = RETRY_DELAY_SECONDS + random.uniform(0, 10)
            print(
                f"Fetch gagal untuk {target['nama_pemda']} ({target['tahun']}): {error}. "
                f"Coba lagi dalam {delay:.0f} detik.",
                flush=True,
            )
            time.sleep(delay)


def load_saved_keys(targets):
    keys_by_year = {}
    for year in targets["tahun"].drop_duplicates():
        output_file = BASE_DIR / f"{OUTPUT_PREFIX}{year}.csv"
        keys_by_year[year] = read_output_keys(output_file)
    return keys_by_year


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--limit", type=int, help="Proses maksimal sejumlah target yang belum selesai")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers harus minimal 1")

    if not TARGET_FILE.exists():
        raise FileNotFoundError(f"Daftar target tidak ditemukan: {TARGET_FILE}")
    targets = pd.read_csv(TARGET_FILE, dtype=str).fillna("")
    required = {
        "tahun", "kode_provinsi", "kode_pemda", "helper", "nama_provinsi",
        "nama_pemda", "status_fetch",
    }
    missing = required.difference(targets.columns)
    if missing:
        raise ValueError(f"Kolom daftar target tidak lengkap: {', '.join(sorted(missing))}")

    account_columns_by_year = {}
    for year in targets["tahun"].drop_duplicates():
        account_file = BASE_DIR / f"akun-tkdd-{year}.csv"
        if not account_file.exists():
            raise FileNotFoundError(f"Daftar akun tidak ditemukan: {account_file}")
        account_columns_by_year[year] = (
            pd.read_csv(account_file, usecols=["Akun"], dtype=str)["Akun"]
            .dropna()
            .str.strip()
            .drop_duplicates()
            .tolist()
        )

    saved_keys_by_year = load_saved_keys(targets)
    target_changed = False
    for index in targets.index:
        key = (targets.at[index, "kode_provinsi"], targets.at[index, "kode_pemda"])
        if key in saved_keys_by_year[targets.at[index, "tahun"]]:
            if targets.at[index, "status_fetch"].strip().lower() not in {"sudah berhasil", "sudah"}:
                targets.at[index, "status_fetch"] = "sudah berhasil"
                target_changed = True
    if target_changed:
        save_targets(targets)

    year_priority = {year: rank for rank, year in enumerate(
        ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017"]
    )}
    pending_indices = [
        index for index in targets.index
        if targets.at[index, "status_fetch"].strip().lower() not in {"sudah berhasil", "sudah"}
    ]
    pending_indices.sort(
        key=lambda index: (year_priority.get(targets.at[index, "tahun"], len(year_priority)), index)
    )
    if args.limit is not None:
        pending_indices = pending_indices[: max(args.limit, 0)]

    total = len(targets)
    print(
        f"Mulai fetch dengan {args.workers} koneksi; urutan prioritas: 2026, 2025, lalu tahun lainnya. "
        f"Target belum selesai: {len(pending_indices)} dari {total}.",
        flush=True,
    )
    if not pending_indices:
        print("Semua target berstatus sudah berhasil.", flush=True)
        return

    futures = {}
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for index in pending_indices:
            target = targets.loc[index].to_dict()
            year = target["tahun"]
            account_columns = account_columns_by_year[year]
            future = executor.submit(
                fetch_until_success,
                index,
                target,
                account_columns,
            )
            futures[future] = index

        for future in as_completed(futures):
            index, target, row = future.result()
            year = target["tahun"]
            output_file = BASE_DIR / f"{OUTPUT_PREFIX}{year}.csv"
            target_key = (target["kode_provinsi"], target["kode_pemda"])
            if target_key not in saved_keys_by_year[year]:
                append_output_row(output_file, row)
                saved_keys_by_year[year].add(target_key)

            targets.at[index, "status_fetch"] = "sudah berhasil"
            save_targets(targets)
            print(
                f"[{year}] {target['nama_pemda']} berhasil; data ditambahkan ke {output_file.name}",
                flush=True,
            )

    print("Semua target berstatus sudah berhasil.", flush=True)


if __name__ == "__main__":
    main()
