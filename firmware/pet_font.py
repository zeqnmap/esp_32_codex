# Compact 5-by-7 uppercase Cyrillic lettering, one hexadecimal row per byte.
LETTERS = {
    "А":"0e11111f111111", "Б":"1f10101e11111e", "В":"1e11111e11111e",
    "Г":"1f101010101010", "Д":"07050505091f11", "Е":"1f10101e10101f",
    "Ё":"0a001f101e101f", "Ж":"1515150e151515", "З":"0e11010601110e",
    "И":"11111315191111", "Й":"0a041113151911", "К":"11121418141211",
    "Л":"07090909090911", "М":"111b1515111111", "Н":"1111111f111111",
    "О":"0e11111111110e", "П":"1f111111111111", "Р":"1e11111e101010",
    "С":"0f10101010100f", "Т":"1f040404040404", "У":"1111110f01110e",
    "Ф":"041f1515151f04", "Х":"11110a040a1111", "Ц":"12121212121f01",
    "Ч":"1111110f010101", "Ш":"1515151515151f", "Щ":"15151515151f01",
    "Ъ":"1810101e11111e", "Ы":"1111111d15151d", "Ь":"1010101e11111e",
    "Э":"0e11010f01110e", "Ю":"1215151d151512", "Я":"0f11110f050911",
}
LETTERS = {c: bytes.fromhex(rows) for c, rows in LETTERS.items()}


def draw_caption(canvas, text, x, y, color):
    for char in text.upper():
        rows = LETTERS.get(char)
        if rows:
            for index, row in enumerate(rows):
                for col in range(5):
                    if row & (16 >> col):
                        canvas.pixel(x + col, y + index, color)
        elif ord(char) < 128:
            canvas.text(char, x, y, color)
        x += 8
