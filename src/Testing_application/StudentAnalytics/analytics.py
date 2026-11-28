from config import SUBJECTS, PASS_MARK


def calculate_results(students):
    results = []

    for student in students:
        marks = [
            int(student[subject])
            for subject in SUBJECTS
        ]

        average = sum(marks) / len(marks)

        status = (
            "PASS"
            if min(marks) >= PASS_MARK
            else "FAIL"
        )

        results.append({
            "name": student["name"],
            "average": round(average, 2),
            "status": status
        })

    return results