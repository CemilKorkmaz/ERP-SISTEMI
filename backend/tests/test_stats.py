"""İstatistik yardımcıları: sayaç artışı, kova seçimi, downsample."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.stats import choose_bucket, counter_increase, downsample, local_day_start


def test_counter_increase_normal():
    start = datetime(2026, 12, 1, 10, 0)
    points = [(start + timedelta(minutes=i), 100.0 + i) for i in range(5)]
    assert counter_increase(points) == 4.0


def test_counter_increase_sayac_sifirlanmasina_dayanikli():
    start = datetime(2026, 12, 1, 10, 0)
    points = [
        (start, 100.0),
        (start + timedelta(minutes=1), 110.0),  # +10
        (start + timedelta(minutes=2), 2.0),  # reset -> sayılmaz
        (start + timedelta(minutes=3), 5.0),  # +3
    ]
    assert counter_increase(points) == 13.0


def test_counter_increase_bos_ve_tek_eleman():
    assert counter_increase([]) == 0.0
    assert counter_increase([(datetime(2026, 12, 1), 5.0)]) == 0.0


def test_choose_bucket():
    assert choose_bucket(60, 240) == 5
    assert choose_bucket(3600, 240) == 15
    assert choose_bucket(86400, 240) == 600
    assert choose_bucket(0) == 5


def test_downsample_ortalama_alir():
    start = datetime(2026, 12, 1, 10, 0)
    points = [(start + timedelta(seconds=i), float(i)) for i in range(10)]
    series = downsample(points, bucket_seconds=10)
    # epoch sınırlarına göre tek kovaya düşer
    assert len(series) == 1
    bucket = series[0]
    assert bucket["count"] == 10
    assert bucket["min"] == 0.0
    assert bucket["max"] == 9.0
    assert bucket["avg"] == 4.5
    assert bucket["ts"].endswith("Z")


def test_local_day_start_utc_ve_uc_saat_geri():
    """Europe/Istanbul UTC+3 olduğu için yerel 00:00 = UTC 21:00 (önceki gün)."""
    moment = datetime(2026, 12, 1, 10, 0)  # UTC
    start = local_day_start(moment)
    assert start == datetime(2026, 11, 30, 21, 0)
