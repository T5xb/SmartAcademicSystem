"""Each student has an academic advisor; their tickets go to that advisor."""

from backend.accounts import store

# Boys go to male advisors, girls to female ones:
#   advisor (m): 441000001, 003, 005, 007, 009    advisor2 (f): 002, 004, 006, 008, 010
#   advisor3 (m): 011, 013, 015, 017, 019         advisor4 (f): 012, 014, 016, 018, 020
#   advisor5 (m): 021-025
ADMIN, ADVISOR, ADVISOR_2, FEMALE_ADVISOR = "admin", "advisor", "advisor3", "advisor2"
MINE, MINE_TOO, OTHERS, GIRL = "441000001", "441000003", "441000011", "441000002"
MY_GROUP = {"441000001", "441000003", "441000005", "441000007", "441000009"}

NEW = {"title": "طلب معادلة مقرر"}


def uid(username):
    return store.get_user_by_username(username)["id"]


def open_ticket(client):
    r = client.post("/api/tickets", json=NEW)
    assert r.status_code == 201, r.text
    return r.json()["ticket"]


def visible_codes(client):
    return {t["code"] for t in client.get("/api/advisor/tickets").json()["tickets"]}


def test_presets_are_five_advisors_with_five_students_each(sign_in):
    sign_in()
    counts = store.advisor_counts()
    advisors = store.list_users("advisor")
    assert len(advisors) == 5
    assert sorted(counts[a["id"]] for a in advisors) == [5] * 5
    assert all(s["advisor_id"] for s in store.list_users("student"))
    assert store.get_user_by_username(OTHERS)["advisor_id"] == uid(ADVISOR_2)
    # A restart neither duplicates nor moves anyone.
    assert store.seed_preset_accounts() == []
    assert store.advisor_counts() == counts


def test_a_ticket_goes_to_the_students_own_advisor_only(sign_in):
    student, advisor, other, admin = sign_in(MINE), sign_in(ADVISOR), sign_in(ADVISOR_2), sign_in(ADMIN)
    ticket = open_ticket(student)
    assert ticket["advisor_id"] == uid(ADVISOR) and ticket["advisor_name"] == "د. خالد العتيبي"

    assert ticket["code"] in visible_codes(advisor)
    assert ticket["code"] not in visible_codes(other)
    assert ticket["code"] in visible_codes(admin)
    assert other.get("/api/advisor/tickets/overview").json()["counts"]["all"] == 0
    assert advisor.get("/api/advisor/tickets/overview").json()["counts"]["new"] == 1
    # Searching by its number doesn't reveal it either.
    assert other.get("/api/advisor/tickets", params={"q": ticket["code"]}).json()["tickets"] == []

    # Another advisor can't open, answer, close or reopen it.
    base = f"/api/advisor/tickets/{ticket['id']}"
    assert other.get(base).status_code == 404
    assert other.post(f"{base}/messages", json={"body": "مرحبا"}).status_code == 404
    assert other.post(f"{base}/close").status_code == 404
    assert other.post(f"{base}/reopen").status_code == 404
    # Its own advisor works as before.
    assert advisor.post(f"{base}/messages", json={"body": "تم"}).json()["ticket"]["status"] == "in_progress"


def test_student_sees_their_advisor(sign_in):
    student = sign_in(MINE)
    assert student.get("/api/tickets").json()["advisor"] == {"name": "د. خالد العتيبي"}


def test_admin_moves_a_student_and_their_tickets_follow(sign_in):
    student, advisor, other, admin = sign_in(MINE), sign_in(ADVISOR), sign_in(ADVISOR_2), sign_in(ADMIN)
    first = open_ticket(student)
    advisor.post(f"/api/advisor/tickets/{first['id']}/close")

    r = admin.patch(f"/api/admin/users/{uid(MINE)}", json={"advisor_id": uid(ADVISOR_2)})
    assert r.status_code == 200, r.text
    assert first["code"] in visible_codes(other) and first["code"] not in visible_codes(advisor)
    assert open_ticket(student)["advisor_id"] == uid(ADVISOR_2)

    users = {u["username"]: u for u in admin.get("/api/admin/users").json()["users"]}
    assert users[MINE]["advisor_name"] == "د. فيصل الدوسري"
    assert users[ADVISOR]["student_count"] == 4 and users[ADVISOR_2]["student_count"] == 6

    # Clearing the advisor puts the student's tickets in the shared pool.
    admin.patch(f"/api/admin/users/{uid(MINE)}", json={"advisor_id": None})
    assert first["code"] in visible_codes(advisor) and first["code"] in visible_codes(other)


def test_admin_cant_assign_a_non_advisor_or_give_a_staff_account_an_advisor(sign_in):
    admin = sign_in(ADMIN)
    url = f"/api/admin/users/{uid(MINE)}"
    assert admin.patch(url, json={"advisor_id": uid(ADMIN)}).status_code == 400
    assert admin.patch(url, json={"advisor_id": uid(MINE_TOO)}).status_code == 400
    assert admin.patch(url, json={"advisor_id": "nope"}).status_code == 400
    admin.patch(f"/api/admin/users/{uid(ADVISOR_2)}", json={"active": False})
    assert admin.patch(url, json={"advisor_id": uid(ADVISOR_2)}).status_code == 400
    assert admin.patch(f"/api/admin/users/{uid(ADVISOR)}", json={"advisor_id": uid(ADVISOR)}).status_code == 400
    # Other edits leave the advisor alone.
    admin.patch(url, json={"name": "أحمد الراشد"})
    assert store.get_user_by_username(MINE)["advisor_id"] == uid(ADVISOR)


def test_disabling_an_advisor_sends_their_tickets_to_the_shared_pool(sign_in):
    student, admin = sign_in(OTHERS), sign_in(ADMIN)
    assert store.assign_unlinked_once() == 0   # what startup runs; everyone already has an advisor
    ticket = open_ticket(student)
    admin.patch(f"/api/admin/users/{uid(ADVISOR_2)}", json={"active": False})

    assert store.get_user_by_username(OTHERS)["advisor_id"] is None
    advisor = sign_in(ADVISOR)
    listed = {t["code"]: t for t in advisor.get("/api/advisor/tickets").json()["tickets"]}
    assert listed[ticket["code"]]["advisor_id"] is None
    assert advisor.get(f"/api/advisor/tickets/{ticket['id']}").status_code == 200
    assert student.get("/api/tickets").json()["advisor"] is None
    # A new ticket of an unassigned student is in the pool too.
    assert open_ticket(student)["advisor_id"] is None
    # Re-enabling doesn't silently move students back, and a restart doesn't either.
    admin.patch(f"/api/admin/users/{uid(ADVISOR_2)}", json={"active": True})
    store.assign_unlinked_once()
    store.seed_preset_accounts()
    assert store.get_user_by_username(OTHERS)["advisor_id"] is None


def test_an_advisor_who_becomes_admin_releases_their_students(sign_in):
    admin = sign_in(ADMIN)
    admin.patch(f"/api/admin/users/{uid(ADVISOR_2)}", json={"role": "admin"})
    assert store.advisor_counts().get(uid(ADVISOR_2)) is None


def test_advisor_sees_only_their_own_students(sign_in):
    advisor, admin = sign_in(ADVISOR), sign_in(ADMIN)
    listed = {s["username"] for s in advisor.get("/api/advisor/students").json()["students"]}
    assert listed == MY_GROUP
    assert advisor.get(f"/api/advisor/students/{uid(OTHERS)}").status_code == 404
    assert len(admin.get("/api/advisor/students").json()["students"]) == 25
    assert admin.get(f"/api/advisor/students/{uid(OTHERS)}").status_code == 200


def test_new_students_get_the_least_loaded_advisor(sign_in):
    admin = sign_in(ADMIN)
    # advisor3 loses two students, so it has the fewest male students;
    # advisor4 loses one, so it has the fewest female ones.
    for username in ("441000011", "441000013"):
        admin.patch(f"/api/admin/users/{uid(username)}", json={"advisor_id": uid(ADVISOR)})
    admin.patch(f"/api/admin/users/{uid('441000012')}", json={"advisor_id": uid(FEMALE_ADVISOR)})
    r = admin.post("/api/admin/users", json={
        "username": "441000099", "name": "طالب جديد", "role": "student", "gender": "male",
    })
    assert r.json()["user"]["advisor_id"] == uid("advisor3")

    client = sign_in()
    r = client.post("/api/auth/register", json={
        "username": "441000098", "name": "طالبة جديدة", "password": "test12345", "gender": "female",
    })
    assert r.status_code == 201, r.text
    assert store.get_user_by_username("441000098")["advisor_id"] == uid("advisor4")


def test_the_one_time_upgrade_links_existing_students_and_tickets(sign_in):
    sign_in()
    loose = store.create_user("441000077", "طالب قديم", "student", "test12345")
    assert loose["advisor_id"] is None
    assert store.assign_unlinked_once() == 1
    assert store.get_user(loose["id"])["advisor_id"]
    assert store.assign_unlinked_once() == 0   # only once


def test_presets_pair_girls_with_female_advisors_and_boys_with_male(sign_in):
    sign_in()
    users = {u["id"]: u for u in store.list_users()}
    students = [u for u in users.values() if u["role"] == "student"]
    assert sum(s["gender"] == "female" for s in students) == 10
    assert all(users[s["advisor_id"]]["gender"] == s["gender"] for s in students)
    assert store.get_user_by_username(GIRL)["advisor_id"] == uid(FEMALE_ADVISOR)


def test_admin_cant_pair_a_girl_with_a_male_advisor(sign_in):
    admin = sign_in(ADMIN)
    r = admin.patch(f"/api/admin/users/{uid(GIRL)}", json={"advisor_id": uid(ADVISOR)})
    assert r.status_code == 400
    assert store.get_user_by_username(GIRL)["advisor_id"] == uid(FEMALE_ADVISOR)


def test_changing_a_students_gender_moves_them_to_a_matching_advisor(sign_in):
    admin = sign_in(ADMIN)
    r = admin.patch(f"/api/admin/users/{uid(MINE)}", json={"gender": "female"})
    assert r.status_code == 200, r.text
    moved = store.get_user_by_username(MINE)
    assert moved["gender"] == "female"
    assert store.get_user(moved["advisor_id"])["gender"] == "female"


def test_a_student_without_gender_gets_any_least_loaded_advisor(sign_in):
    admin = sign_in(ADMIN)
    r = admin.post("/api/admin/users", json={"username": "441000097", "name": "طالب", "role": "student"})
    assert r.json()["user"]["advisor_id"]


def test_old_presets_get_genders_names_and_matching_advisors(sign_in):
    """An installation from before genders: no gender, an old name, and a girl
    linked to a male advisor by the earlier grouping."""
    from sqlalchemy import text

    from backend.accounts.db import get_engine

    sign_in()
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE sas_users SET gender = NULL"))
        conn.execute(text("UPDATE sas_users SET name = 'غادة الصاعدي' WHERE username = '441000022'"))
    store.set_advisor(uid(GIRL), uid(ADVISOR))
    store.set_meta(store.ADVISOR_LINKS_KEY, "done")

    store.seed_preset_accounts()
    assert store.get_user_by_username("441000022")["name"] == "سعود الثبيتي"
    assert store.get_user_by_username(GIRL)["gender"] == "female"
    assert store.get_user_by_username(GIRL)["advisor_id"] == uid(FEMALE_ADVISOR)
