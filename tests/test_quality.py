from footage import quality

ENCODE = ["-an", "-crf", "20"]


def names(*paths):
    return [q.path.stem for _, q in quality.rank([quality.measure(path) for path in paths])]


def test_enlarged_copy_is_not_better(street, edit):
    small = edit(street, "q-small.mp4", "-vf", "scale=80:-2", *ENCODE)
    enlarged = edit(small, "q-enlarged.mp4", "-vf", "scale=640:-2", *ENCODE)
    sharp = edit(street, "q-sharp.mp4", *ENCODE)
    assert names(enlarged, small, sharp)[0] == "q-sharp"
    measured = [quality.measure(p).useful_lines for p in (small, enlarged)]
    assert measured[1] < 1.3 * measured[0]


def test_whole_copy_with_sound_comes_first(street, edit):
    short = edit(street, "q-short.mp4", "-t", "6", "-c:a", "copy", "-crf", "20")
    silent = edit(street, "q-silent.mp4", *ENCODE)
    assert names(short, silent, street) == ["street", "q-silent", "q-short"]


def test_borders_do_not_count_as_detail(street, edit):
    bars = edit(street, "q-bars.mp4", "-vf", "pad=320:568:0:164:black", *ENCODE)
    plain, padded = (quality.measure(p).useful_lines for p in (street, bars))
    assert padded <= 1.1 * plain
