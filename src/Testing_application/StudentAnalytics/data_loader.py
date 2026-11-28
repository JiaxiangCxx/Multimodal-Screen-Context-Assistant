import csv
from config import DATA_FILE


def load_students():
    students = []

    with open(DATA_FILE, "r") as file:
        reader = csv.DictReader(file)

        for row in reader:
            students.append(row)

    return students