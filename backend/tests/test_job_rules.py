import pytest

from app.config import Settings
from app.job_rules import JobRuleError, check_total_duration, plan_inputs, sanitize_filename

S = Settings(_env_file=None)
MB = 1024 * 1024


def clips(*names, size=10 * MB):
    return [(n, size) for n in names]


def test_orders_clips_by_number_and_derives_content_types():
    planned = plan_inputs(clips("2.mov", "1.mp4", "3.webm"), None, S)
    assert [(p.clip_number, p.content_type) for p in planned] == [
        (1, "video/mp4"),
        (2, "video/quicktime"),
        (3, "video/webm"),
    ]


def test_inspiration_is_optional_and_comes_last_without_a_number():
    planned = plan_inputs(clips("1.mp4"), ("my reference.MP4", 5 * MB), S)
    assert planned[-1].input_type == "inspiration"
    assert planned[-1].clip_number is None
    assert planned[-1].extension == ".mp4"


@pytest.mark.parametrize("names", [["2.mp4"], ["1.mp4", "3.mp4"], ["1.mp4", "1.mov"]])
def test_rejects_gaps_and_repeats(names):
    with pytest.raises(JobRuleError):
        plan_inputs(clips(*names), None, S)


@pytest.mark.parametrize("name", ["intro.mp4", "01.mp4", "1a.mp4", "0.mp4", "-1.mp4", "１.mp4"])
def test_rejects_names_that_are_not_the_clip_number(name):
    with pytest.raises(JobRuleError):
        plan_inputs(clips(name), None, S)


def test_rejects_zero_and_eleven_clips():
    with pytest.raises(JobRuleError):
        plan_inputs([], None, S)
    with pytest.raises(JobRuleError):
        plan_inputs(clips(*[f"{i}.mp4" for i in range(1, 12)], size=MB), None, S)


def test_accepts_ten_clips():
    assert len(plan_inputs(clips(*[f"{i}.mp4" for i in range(1, 11)], size=MB), None, S)) == 10


@pytest.mark.parametrize("name", ["1.exe", "1.mp4.exe", "1.php", "1", "1.gif", "1.mp3"])
def test_rejects_unsupported_types(name):
    with pytest.raises(JobRuleError):
        plan_inputs(clips(name), None, S)


def test_rejects_oversize_empty_and_total():
    with pytest.raises(JobRuleError):
        plan_inputs([("1.mp4", S.job_max_clip_size_bytes + 1)], None, S)
    with pytest.raises(JobRuleError):
        plan_inputs([("1.mp4", 0)], None, S)
    with pytest.raises(JobRuleError):
        plan_inputs(clips("1.mp4"), ("ref.mp4", S.job_max_inspiration_size_bytes + 1), S)
    # each clip fits, the batch does not
    big = S.job_max_clip_size_bytes
    with pytest.raises(JobRuleError):
        plan_inputs(clips("1.mp4", "2.mp4", "3.mp4", "4.mp4", size=big), None, S)


def test_sanitize_filename_strips_paths_and_control_characters():
    assert sanitize_filename("../../etc/1.mp4") == "1.mp4"
    assert sanitize_filename("C:\\Users\\me\\1.mp4") == "1.mp4"
    assert sanitize_filename('a"b\r\nc.mp4') == "abc.mp4"
    assert sanitize_filename("..") == ""
    assert len(sanitize_filename("x" * 500 + ".mp4")) == 100


def test_total_duration_cap_counts_clips_only():
    check_total_duration([60, 60, 60], S)  # exactly 180 s is allowed
    with pytest.raises(JobRuleError):
        check_total_duration([60, 60, 60.5], S)
