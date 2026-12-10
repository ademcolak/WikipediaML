"""Komut satırı girişi: ``python -m wikipediaml path "A" "B"`` (depo kökünden).

Yalnız ``scripts/find_path.py``'ye devreder; seçenekler ve çıkış kodları onunkilerdir.
"""
import sys

USAGE = 'Kullanım: python -m wikipediaml path "Başlangıç" "Hedef" [seçenekler]   (seçenekler: path --help)'


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] != "path":
        print(USAGE, file=sys.stderr)
        return 2
    from scripts.find_path import main as find_path_main
    return find_path_main(argv[1:], prog="python -m wikipediaml path")


if __name__ == "__main__":
    sys.exit(main())
