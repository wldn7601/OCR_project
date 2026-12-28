"""
영수증 이미지 전처리.

순서가 중요하다: 노이즈는 이진화 '전에' 줄여야 점으로 굳지 않고,
기울기는 노이즈가 제거된 글자만 보고 계산해야 정확하다.

  1. 크기 정규화   — 긴 변 MAX_SIDE 이하로 축소 (휴대폰 사진 4000px → 2000px)
  2. 흑백 변환
  3. 노이즈 제거   — 노이즈 세기를 추정해 Non-Local Means 강도를 자동 결정
  4. 조명 보정     — 배경(종이) 밝기를 추정해 나눠서 그림자 제거
  5. 기울기 보정   — 작은 점을 제거한 글자 마스크로 투영 프로파일 탐색
  6. 대비 정리     — 배경은 흰색, 글자는 진하게 (회색조 유지: 직접 이진화하면 '합계'를 '한계'로 읽는 등 오히려 나빠짐)
  7. 글자 크기 보정 — 글자 높이가 30px 미만이면 확대 (작은 한 자리 수량 숫자 누락 감소)
"""
from pathlib import Path

import cv2
import numpy as np

MAX_SIDE = 2000          # 이보다 큰 이미지는 축소 (OCR 정확도는 유지되고 전송량/시간이 줄어든다)
MAX_SKEW_DEG = 15        # 탐색할 최대 기울기
MIN_ROTATE_DEG = 0.3     # 이보다 작은 기울기는 회전하지 않는다 (불필요한 보간으로 글자가 흐려짐)
WHITE_CUTOFF = 215       # 대비 정리 후 이 값보다 밝으면 배경(흰색)으로 본다
MIN_TEXT_HEIGHT = 30     # 글자 높이가 이보다 작으면 확대
TARGET_TEXT_HEIGHT = 40
MAX_UPSCALE = 2.0


def _odd(n: int) -> int:
    n = int(n)
    return n if n % 2 else n + 1


def estimate_noise(gray: np.ndarray) -> float:
    """가우시안 노이즈 표준편차 추정 (중앙값 필터와의 차이를 이용한 robust 추정)."""
    diff = gray.astype(np.int16) - cv2.medianBlur(gray, 3).astype(np.int16)
    return float(1.4826 * np.median(np.abs(diff - np.median(diff))))


def remove_noise(gray: np.ndarray) -> tuple[np.ndarray, float]:
    sigma = estimate_noise(gray)
    if sigma < 2:                      # 깨끗한 스캔은 건드리지 않는다 (글자 획 손상 방지)
        return gray, sigma
    h = float(np.clip(sigma * 1.3, 3, 25))
    return cv2.fastNlMeansDenoising(gray, None, h=h, templateWindowSize=7, searchWindowSize=21), sigma


def correct_illumination(gray: np.ndarray) -> np.ndarray:
    """배경(종이) 밝기를 추정해서 나눈다 → 그림자/조명 얼룩 제거, 배경 ≈ 255."""
    k = _odd(max(15, min(gray.shape) // 40))
    background = cv2.dilate(gray, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))   # 글자(어두운 부분) 지우기
    background = cv2.medianBlur(background, _odd(k * 2 + 1))
    return cv2.divide(gray, background, scale=255)


def text_mask(gray: np.ndarray) -> np.ndarray:
    """글자만 255인 마스크. 작은 연결 요소(남은 노이즈 점)는 제거한다."""
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    min_area = max(4, int(gray.shape[0] * gray.shape[1] * 2e-6))
    keep = np.zeros(n, dtype=bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= min_area
    return np.where(keep[labels], 255, 0).astype(np.uint8)


def estimate_text_height(mask: np.ndarray) -> float | None:
    """글자(연결 요소) 높이의 중앙값. 한글은 자모가 붙어 있어 글자 하나가 대체로 한 덩어리다."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    hs = stats[1:, cv2.CC_STAT_HEIGHT]
    ws = stats[1:, cv2.CC_STAT_WIDTH]
    # 점선(---)이나 가로줄, 아주 작은 점은 제외
    hs = hs[(hs >= 6) & (ws < hs * 3) & (hs < mask.shape[0] * 0.2)]
    return float(np.median(hs)) if len(hs) >= 10 else None


def estimate_skew(mask: np.ndarray) -> float:
    """
    투영 프로파일 방식 기울기 추정.
    이미지를 여러 각도로 돌려 보며 '가로줄 합계'의 변동이 가장 큰 각도를 찾는다.
    (글자 줄이 수평이 되면 줄/줄 사이가 뚜렷이 갈라져 변동이 커진다)
    """
    scale = 800 / max(mask.shape)
    small = cv2.resize(mask, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else mask
    h, w = small.shape
    center = (w / 2, h / 2)

    def score(angle):
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(small, M, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        profile = rotated.sum(axis=1, dtype=np.float64)
        return float(np.sum(np.diff(profile) ** 2))

    coarse = np.arange(-MAX_SKEW_DEG, MAX_SKEW_DEG + 0.01, 1.0)
    best = max(coarse, key=score)
    fine = np.arange(best - 1, best + 1.001, 0.1)
    return float(round(max(fine, key=score), 2))


def rotate(gray: np.ndarray, angle: float) -> np.ndarray:
    """모서리가 잘리지 않도록 캔버스를 키워서 회전, 빈 곳은 흰색."""
    if abs(angle) < MIN_ROTATE_DEG:
        return gray
    h, w = gray.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    cos, sin = abs(M[0, 0]), abs(M[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    M[0, 2] += nw / 2 - w / 2
    M[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(gray, M, (nw, nh), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=255)


def stretch_contrast(gray: np.ndarray) -> np.ndarray:
    """하위 1% → 0, 배경(상위) → 255 로 늘린다. 바랜 잉크를 진하게."""
    lo = np.percentile(gray, 1)
    hi = np.percentile(gray, 60)        # 영수증은 대부분이 배경이므로 60%면 이미 종이색
    if hi - lo < 10:
        return gray
    out = np.clip((gray.astype(np.float32) - lo) * (255.0 / (hi - lo)), 0, 255)
    out[out > WHITE_CUTOFF] = 255       # 조명 보정 후 남은 옅은 얼룩은 배경으로 정리 (글자 가장자리 회색은 유지)
    return out.astype(np.uint8)


def preprocess_image(src: Path, dst: Path) -> dict:
    """
    src 이미지를 전처리해 dst(PNG 권장)에 저장하고, 적용 내역을 반환한다.
    """
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)          # EXIF 회전 정보는 imread가 자동 반영
    if img is None:
        raise ValueError(f"이미지를 읽을 수 없습니다: {src}")
    orig_h, orig_w = img.shape[:2]

    scale = min(1.0, MAX_SIDE / max(orig_h, orig_w))
    if scale < 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    denoised, sigma = remove_noise(gray)
    flat = correct_illumination(denoised)
    mask = text_mask(flat)
    angle = estimate_skew(mask)
    straight = rotate(flat, angle)
    if max(straight.shape) > MAX_SIDE:          # 회전으로 캔버스가 커진 만큼 다시 맞춘다
        f = MAX_SIDE / max(straight.shape)
        straight = cv2.resize(straight, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    out = stretch_contrast(straight)

    # 글자가 작으면 확대 (OCR 엔진은 글자 높이 30px 이상에서 한 자리 숫자를 덜 놓친다)
    text_h = estimate_text_height(mask)
    upscale = 1.0
    if text_h and text_h < MIN_TEXT_HEIGHT:
        upscale = min(MAX_UPSCALE, TARGET_TEXT_HEIGHT / text_h, MAX_SIDE / max(out.shape))
        if upscale > 1.05:
            out = cv2.resize(out, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
        else:
            upscale = 1.0

    dst.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(dst), out):
        raise RuntimeError(f"전처리 이미지 저장 실패: {dst}")

    return {
        "original_size": [orig_w, orig_h],
        "output_size": [out.shape[1], out.shape[0]],
        "resize_scale": round(scale, 3),
        "noise_sigma": round(sigma, 1),
        "skew_angle": angle,
        "rotated": abs(angle) >= MIN_ROTATE_DEG,
        "text_height_px": round(text_h, 1) if text_h else None,
        "upscale": round(upscale, 2),
    }
