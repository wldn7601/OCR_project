"""전처리 단위 테스트 (API 호출 없음)."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from services.preprocess_service import estimate_skew, preprocess_image, remove_noise, rotate, text_mask

FIXTURES = Path(__file__).parent / "fixtures" / "receipts"


def _synthetic_receipt(angle: float, noise: float = 0.0) -> np.ndarray:
    img = np.full((900, 700), 235, np.uint8)
    for i in range(14):
        y = 60 + i * 55
        cv2.putText(img, f"ITEM {i:02d}      {1000 + i * 250:,}", (40, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 40, 2)
    img = rotate(img, angle)
    if noise:
        img = np.clip(img + np.random.default_rng(0).normal(0, noise, img.shape), 0, 255).astype(np.uint8)
    return img


@pytest.mark.parametrize("angle", [-8, -3, 0, 2.5, 6])
def test_estimate_skew_recovers_rotation(angle):
    img = _synthetic_receipt(angle)
    est = estimate_skew(text_mask(img))
    assert est == pytest.approx(-angle, abs=0.3)


def test_estimate_skew_survives_heavy_noise():
    """개선 전에는 노이즈 점이 전부 '글자'로 잡혀 기울기가 0°로 계산되었다."""
    img = _synthetic_receipt(4, noise=20)
    den, _ = remove_noise(img)
    assert estimate_skew(text_mask(den)) == pytest.approx(-4, abs=0.5)


def test_clean_image_is_not_denoised():
    img = _synthetic_receipt(0)
    out, sigma = remove_noise(img)
    assert sigma < 2 and out is img


@pytest.mark.parametrize("name, expected_angle", [
    ("01_clean_mart", 0.0), ("02_photo_cafe", -4.0), ("03_cash_restaurant", 1.5), ("04_bigphoto_mart", -2.0),
])
def test_fixture_receipts(tmp_path, name, expected_angle):
    info = preprocess_image(FIXTURES / f"{name}.jpg", tmp_path / "out.png")
    assert info["skew_angle"] == pytest.approx(expected_angle, abs=0.3)
    assert max(info["output_size"]) <= 2000
    assert (tmp_path / "out.png").exists()


def test_unreadable_file_raises(tmp_path):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not an image")
    with pytest.raises(ValueError):
        preprocess_image(bad, tmp_path / "out.png")
