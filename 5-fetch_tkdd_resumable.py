"""Fetch TKDD records one target at a time and resume from the target CSV."""

import os
import re
import time
import argparse
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup


BASE_DIR = Path(__file__).resolve().parent
TARGET_FILE = BASE_DIR / "daftar_target_fetch_tkdd.csv"
REQUEST_TIMEOUT_SECONDS = 45
RETRY_DELAY_SECONDS = 60
SUCCESS_DELAY_SECONDS = 1
OUTPUT_PREFIX = "data-tkdd-"


def save_targets(targets):
    temp_file = TARGET_FILE.with_suffix(TARGET_FILE.suffix + ".tmp")
    targets.to_csv(temp_file, index=False)
    os.replace(temp_file, TARGET_FILE)


def clean_number(text):
    value = text.strip().replace(" M", "").replace("\xa0", "")
    if value in {"", "-", "—"}:
        return ""
    return value.replace(".", "").replace(",", ".")


def scrape_target(session, target, account_columns):
    params = {
        "tahun": target["tahun"],
        "provinsi": target["kode_provinsi"],
        "pemda": target["kode_pemda"],
    }
    response = session.get(
        "https://djpk.kemenkeu.go.id/portal/data/tkdd",
        params=params,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    table = soup.find("div", {"id": "tbl_data"})
    if table is None:
        raise ValueError("Tabel TKDD tidak ditemukan; halaman mungkin maintenance atau respons berubah")

    cells_by_row = [row.find_all("td") for row in table.find_all("tr")]
    values = {column: "" for column in account_columns}
    account_names = {
        column[: -len(" (Anggaran)")]
        for column in account_columns
        if column.endswith(" (Anggaran)")
    }
    for cells in cells_by_row:
        texts = [re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip() for cell in cells]
        # The DJPK table includes an ordinal cell before the account label.
        # Match the label anywhere in the row, then read its next two value cells.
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit",
        type=int,
        help="Proses maksimal sejumlah target yang belum selesai",
    )
    args = parser.parse_args()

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

    years = targets["tahun"].drop_duplicates().tolist()
    account_columns_by_year = {}
    for year in years:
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

    session = requests.Session()
    total = len(targets)
    saved_keys_by_year = {}
    pending_indices = [
        index for index in targets.index
        if targets.at[index, "status_fetch"].strip().lower() not in {"sudah berhasil", "sudah"}
    ]
    if args.limit is not None:
        pending_indices = pending_indices[: max(args.limit, 0)]
    for index in pending_indices:
        status = targets.at[index, "status_fetch"].strip().lower()
        if status in {"sudah berhasil", "sudah"}:
            continue

        target = targets.loc[index].to_dict()
        year = target["tahun"]
        output_file = BASE_DIR / f"{OUTPUT_PREFIX}{year}.csv"
        account_columns = account_columns_by_year[year]

        # Recover safely if the previous run appended a row but stopped before
        # saving the corresponding status change.
        if year not in saved_keys_by_year:
            saved_keys_by_year[year] = set()
            if output_file.exists() and output_file.stat().st_size:
                existing = pd.read_csv(
                    output_file,
                    usecols=["kode_provinsi", "kode_pemda"],
                    dtype=str,
                )
                saved_keys_by_year[year] = set(
                    zip(existing["kode_provinsi"], existing["kode_pemda"])
                )

        target_key = (target["kode_provinsi"], target["kode_pemda"])
        if target_key in saved_keys_by_year[year]:
            targets.at[index, "status_fetch"] = "sudah berhasil"
            save_targets(targets)
            continue

        while True:
            try:
                row = scrape_target(session, target, account_columns)
                frame = pd.DataFrame([row])
                write_header = not output_file.exists() or output_file.stat().st_size == 0
                frame.to_csv(output_file, mode="a", header=write_header, index=False)
                saved_keys_by_year[year].add(target_key)
                targets.at[index, "status_fetch"] = "sudah berhasil"
                save_targets(targets)
                print(
                    f"[{index + 1}/{total}] {target['nama_pemda']} ({year}) berhasil; "
                    f"data ditambahkan ke {output_file.name}",
                    flush=True,
                )
                time.sleep(SUCCESS_DELAY_SECONDS)
                break
            except (requests.RequestException, ValueError, KeyError, TypeError) as error:
                print(
                    f"Fetch gagal untuk {target['nama_pemda']} ({year}): {error}. "
                    f"Coba lagi dalam {RETRY_DELAY_SECONDS} detik.",
                    flush=True,
                )
                time.sleep(RETRY_DELAY_SECONDS)

    print("Semua target berstatus sudah berhasil.", flush=True)


if __name__ == "__main__":
    main()
