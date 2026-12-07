import unicodedata

OTHER_INITIAL = '#'
INITIAL_SELECTION = [(letter, letter) for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'] + [
    (OTHER_INITIAL, OTHER_INITIAL),
]
SPECIAL_LETTERS = {'Ł': 'L', 'Ø': 'O', 'Đ': 'D', 'Æ': 'A', 'Œ': 'O'}

def name_initial(name):
    """ Calcula la inicial del nombre. """
    for char in unicodedata.normalize('NFKD', name or ''):
        if unicodedata.combining(char) or not char.isalnum():
            continue
        letter = char.upper()[0]
        letter = SPECIAL_LETTERS.get(letter, letter)
        return letter if 'A' <= letter <= 'Z' else OTHER_INITIAL
    return OTHER_INITIAL
