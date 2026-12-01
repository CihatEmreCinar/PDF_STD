import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.theme import PAGE, PAGE_TEXT, THEMES


def _luminance(hex_color):
    channels = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
              for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(foreground, background):
    first, second = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (first + 0.05) / (second + 0.05)


def main():
    failures = []
    reports = []
    for theme_name, tokens in THEMES.items():
        backgrounds = ("BG", "SURFACE", "SURFACE_2", "CANVAS", "ACCENT_SUBTLE")
        text_roles = (
            "TEXT", "TEXT_SECONDARY", "TEXT_MUTED", "TEXT_DISABLED",
            "SUCCESS", "WARNING", "DANGER", "NEON_CYAN", "NEON_SKY",
        )
        values = []
        for foreground_role in text_roles:
            for background_role in backgrounds:
                ratio = contrast(tokens[foreground_role], tokens[background_role])
                values.append(ratio)
                if ratio < 4.5:
                    failures.append((theme_name, foreground_role, background_role, ratio))
        accent_ratio = contrast(tokens["ACCENT_TEXT"], tokens["NEON_AZURE"])
        values.append(accent_ratio)
        if accent_ratio < 4.5:
            failures.append((theme_name, "ACCENT_TEXT", "NEON_AZURE", accent_ratio))
        selection_ratio = contrast(tokens["ACCENT_TEXT"], tokens["SELECTION"])
        values.append(selection_ratio)
        if selection_ratio < 4.5:
            failures.append((theme_name, "ACCENT_TEXT", "SELECTION", selection_ratio))
        page_ratio = contrast(PAGE_TEXT, PAGE)
        values.append(page_ratio)
        reports.append((theme_name, min(values), len(values)))
    for name, minimum, pairs in reports:
        print(f"{name}: minimum={minimum:.2f}:1, pairs={pairs}")
    if failures:
        for name, foreground, background, ratio in failures:
            print(f"FAIL {name}: {foreground} on {background} = {ratio:.2f}:1")
        raise SystemExit(1)
    print("PASS: all measured text/background pairs meet WCAG AA (4.5:1).")


if __name__ == "__main__":
    main()
