from data_loader import load_students
from analytics import calculate_results
from report import generate_report


def main():
    print("Starting Student Analytics System...")

    students = load_students()

    results = calculate_results(students)

    generate_report(results)


if __name__ == "__main__":
    main()