def generate_report(results):
    print("=" * 45)
    print("STUDENT PERFORMANCE REPORT")
    print("=" * 45)

    for student in results:
        print(
            f"{student['name']:12} "
            f"{student['average']:8.2f} "
            f"{student['status']}"
        )

    topper = max(
        results,
        key=lambda student: student["average"]
    )

    print("-" * 45)
    print("Top performer:", topper["name"])
    print("Average:", topper["average"])