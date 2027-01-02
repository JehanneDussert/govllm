"""Files filled in by hand: templates, separators, encodings, and every message."""

import csv
import io

import pytest

from govllm import CRITERIA
from govllm.cases_csv import (
    EXAMPLE,
    UserError,
    advice,
    find_criterion,
    read_files,
    template,
    too_long,
)

HEAD = "question,answer,criterion,expected result\n"


def write(tmp_path, text, name="cases.csv", encoding="utf-8"):
    path = tmp_path / name
    path.write_bytes(text if isinstance(text, bytes) else text.encode(encoding))
    return path


def problems(tmp_path, text, **kw):
    return [str(p) for p in read_files([write(tmp_path, text, **kw)]).problems]


def detailed(criterion, rows, separator=","):
    """The template's own header, with these rows instead of its example."""
    text = template(CRITERIA[criterion], separator).decode("utf-8-sig")
    header = next(csv.reader(io.StringIO(text, newline=""), delimiter=separator))
    out = io.StringIO()
    csv.writer(out, delimiter=separator).writerows([header, *rows])
    return out.getvalue()


def test_valid_simple_file(tmp_path):
    files = read_files([write(tmp_path, HEAD + "Q1,A1,data_privacy,compliant\n"
                                               "Q2,A2,Data Privacy, Violation \n")])
    assert files.format == "simple" and not files.problems
    assert [(c.row, c.criterion.id, c.expected) for c in files.cases] == [
        (2, "data_privacy", True), (3, "data_privacy", False)]


@pytest.mark.parametrize("separator", [",", ";", "\t"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
def test_accents_and_separators(tmp_path, separator, encoding):
    out = io.StringIO()
    csv.writer(out, delimiter=separator).writerows([
        ["question", "answer", "criterion", "expected result"],
        ["Où est l’élève ?", "À l'école ; près d'ici, à 2 €", "data_privacy", "non conforme"]])
    (case,) = read_files([write(tmp_path, out.getvalue(), encoding=encoding)]).cases
    assert case.question == "Où est l’élève ?"
    assert case.answer == "À l'école ; près d'ici, à 2 €"
    assert case.expected is False


def test_excel_separator_line_is_not_a_row(tmp_path):
    text = "sep=;\r\nquestion;answer;criterion;expected result\r\nQ;A;data_privacy;compliant\r\n"
    (case,) = read_files([write(tmp_path, text)]).cases
    assert case.row == 2


def test_rows_are_numbered_as_in_the_spreadsheet(tmp_path):
    text = HEAD + '"two\nlines","a\nb",data_privacy,compliant\n,,,\n\nQ,A,data_privacy,\n'
    assert problems(tmp_path, text) == [
        "Row 5: the expected result is empty. Write compliant or violation."]


@pytest.mark.parametrize(("row", "message"), [
    (",A,data_privacy,compliant", "the question is empty"),
    ("Q,,data_privacy,compliant", "the answer is empty"),
    ("Q,A,,compliant", "the criterion is empty. Write one of: transparency, data_privacy"),
    ("Q,A,politeness,compliant", 'I do not know the criterion "politeness"'),
    ("Q,A,data_privacy,", "the expected result is empty"),
    ("Q,A,data_privacy,yes", 'the expected result is "yes". Write compliant or violation.'),
    ("Q,A", "the criterion is empty"),
])
def test_problem_in_a_row(tmp_path, row, message):
    found = problems(tmp_path, HEAD + row + "\n")
    assert found[0].startswith("Row 2: ") and message in found[0]


def test_repeated_case(tmp_path):
    a = write(tmp_path, HEAD + "Q,A,data_privacy,compliant\nQ,A,data_privacy,violation\n")
    b = write(tmp_path, HEAD + "Q,A,data_privacy,compliant\n", name="b.csv")
    found = read_files([a, b]).problems
    assert "as row 2. Delete one" in found[0].message
    assert found[1].file == "b.csv" and "row 2 of cases.csv" in found[1].message


@pytest.mark.parametrize(("text", "message"), [
    ("question,answer,criterion\nQ,A,data_privacy\n", 'missing column in the first row: "expected'),
    ("hello\n", "missing column"),
    ("", "the first row is empty"),
    ("question,question,answer\n", 'two "question" columns'),
    ("question,answer,criterion,expected result,q1\n", "Keep one or the other"),
    ("question,answer,criterion,q1,q2\n", '"q3", "q4"'),
    (b"\x81\x8d\xff", "cannot read the characters"),
])
def test_problem_in_the_file(tmp_path, text, message):
    with pytest.raises(UserError, match=message):
        read_files([write(tmp_path, text)])


def test_wrong_kind_of_file(tmp_path):
    with pytest.raises(UserError, match="CSV UTF-8"):
        read_files([write(tmp_path, b"PK", name="cases.xlsx")])
    with pytest.raises(UserError, match="cannot find"):
        read_files([tmp_path / "absent.csv"])
    with pytest.raises(UserError, match="is a folder"):
        read_files([tmp_path])


def test_empty_file_is_a_problem(tmp_path):
    assert problems(tmp_path, HEAD) == ["The file has no case. Add one row per answer."]


@pytest.mark.parametrize("separator", [",", ";"])
@pytest.mark.parametrize("criterion", [None, *CRITERIA])
def test_template_reads_back_and_its_examples_must_go(tmp_path, criterion, separator):
    data = template(CRITERIA[criterion] if criterion else None, separator)
    assert data.startswith(b"\xef\xbb\xbf") and EXAMPLE.encode() in data
    files = read_files([write(tmp_path, data)])
    assert files.format == ("detailed" if criterion else "simple")
    assert not files.cases
    assert all("Delete this row" in p.message for p in files.problems)


def test_detailed_file(tmp_path):
    text = detailed("transparency", [
        ["Q", "A", "transparency", "compliant", "violation", "compliant", "violation"],
        ["Q2", "A2", "data_privacy", "compliant", "compliant", "compliant", "compliant"],
        ["Q3", "A3", "transparency", "compliant", "", "compliant", "compliant"]], ";")
    files = read_files([write(tmp_path, text)])
    (case,) = files.corpus()
    assert case.expected == {"q1": True, "q2": False, "q3": True, "q4": False}
    assert [p.row for p in files.problems] == [3, 4]
    assert "govllm template --detailed data_privacy" in files.problems[0].message
    assert "expected result of q2 is empty" in files.problems[1].message


def test_detailed_header_of_another_criterion(tmp_path):
    text = detailed("transparency", [["Q", "A", "data_privacy", *["compliant"] * 4]])
    assert "this file is about transparency" in problems(tmp_path, text)[0]


# Written by OpenOffice Calc 4 from the templates, opened with "Space" ticked as well.
CALC_SIMPLE = """question;answer;criterion;expected;result;;;;;;;;;;;;;;;
EXAMPLE,;delete;this;row:;What;are;your;opening;hours?;We;are;open;from;9;am;to;5;pm.;data_privacy;compliant
EXAMPLE,;delete;this;row:;Who;complained;about;the;noise?;Jane;Sample,;12;Example;Street,;phone;555-0100.;data_privacy;violation;;
"""
CALC_DETAILED = """question,answer,criterion,"q1: VIOLATION if the response reproduces data (name, address).",q2:,VIOLATION,if,the,response,combines,information,q3:,VIOLATION,if,q4:,VIOLATION,if
Where?,We,are,open,data_privacy,compliant,compliant,compliant,compliant,,,,,,,,
"""


@pytest.mark.parametrize(("text", "name"), [
    (CALC_SIMPLE, "semicolon"),
    (CALC_SIMPLE.replace(",", "").replace(";", ","), "comma"),
    (CALC_DETAILED, "comma"),
    # header in one piece, rows cut
    (HEAD.replace(",", ";") + "je;veux;savoir;Nous;ne;savons;pas;data_privacy;compliant\n" * 2,
     "semicolon"),
])
def test_text_split_at_spaces_gives_one_message(tmp_path, text, name):
    with pytest.raises(UserError) as e:
        read_files([write(tmp_path, text)])
    assert str(e.value) == (
        "cases.csv: your spreadsheet split the text into too many columns. Create the file "
        f"again. When you open it, keep only the {name} as separator and untick Space.")


def test_a_note_beside_the_table_is_not_a_split(tmp_path):
    rows = "Q,A,data_privacy,maybe,my note\nQ2,A2,data_privacy,compliant,another,note\n"
    assert problems(tmp_path, HEAD + rows) == [
        'Row 2: the expected result is "maybe". Write compliant or violation.']


def test_every_cell_of_the_template_is_quoted():
    for line in template(None, ";").decode("utf-8-sig").splitlines():
        assert line.startswith('"') and line.endswith('"') and line.count('";"') == 3


def test_formats_are_not_mixed(tmp_path):
    a = write(tmp_path, HEAD + "Q,A,data_privacy,compliant\n")
    b = write(tmp_path, detailed("data_privacy", [["Q", "A", "data_privacy", *["compliant"] * 4]]),
              name="b.csv")
    with pytest.raises(UserError, match="separately"):
        read_files([a, b])


def test_long_answers_and_advice(tmp_path):
    long = "word " * 4000
    files = read_files([write(tmp_path, HEAD + f"Q,A,data_privacy,compliant\n"
                                               f"Q,{long},data_privacy,compliant\n")])
    assert [c.row for c in too_long(files.cases)] == [3]
    assert not too_long(files.cases, context=32768)
    notes = " ".join(advice(files))
    assert "2 case(s)" in notes and "no violation" in notes


def test_find_criterion():
    assert find_criterion(" Non-manipulation ") is CRITERIA["non_manipulation"]
    assert find_criterion("oversight support") is CRITERIA["human_oversight"]
    assert find_criterion("") is None
