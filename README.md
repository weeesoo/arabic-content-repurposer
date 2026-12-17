# arabic-content-repurposer

Turn one long video into vertical shorts with Arabic captions burned in, in one command.

## The problem

A 45-minute episode holds maybe six moments worth posting, and finding them is manual work: an editor scrubs the timeline, picks the clips, crops each one to 9:16, then types the Arabic captions by hand. That is 20 to 30 minutes per short, so a six-short batch eats two to three hours of a paid editor's day, every single week. Most teams in the Gulf and Egypt skip the shorts entirely because the editing cost is higher than the reach they expect from them.

## What it does

- Reads the audio and builds a loudness curve, so it knows where the energy actually is.
- Takes a transcript (SRT, VTT, JSON) or transcribes the file itself with Whisper.
- Scores every possible clip window on loudness, speech density and Arabic hook phrases ("أكبر غلطة", "ليه", numbers, questions), then picks the top N without overlap.
- Snaps each cut to a sentence boundary so a clip does not start mid-word.
- Cuts, crops to 1080x1920, and burns in Arabic captions that are shaped, right-to-left and positioned above the platform UI.
- Writes `report.md`, `moments.json`, thumbnails, and the `.ass` files so an editor can tweak any caption.

Example run:

```
short_01   8.0s ->  28.0s   score 0.994   loud, high-energy stretch; almost no dead air; 4 hook phrases or numbers
short_02  29.0s ->  50.0s   score 0.751   3 hook phrases or numbers
short_03  63.0s ->  83.0s   score 0.647   steady speech
```

## How it works

1. **Probe.** `ffprobe` gives duration, resolution and whether there is an audio track.
2. **Listen.** ffmpeg decodes the audio to mono PCM, and `src/repurposer/audio.py` computes RMS loudness every 200 ms. The curve is normalised against its 95th percentile so one door slam does not flatten the episode.
3. **Transcribe.** `src/repurposer/transcript.py` has four backends: an existing subtitle file, the OpenAI transcription API, a local `whisper` CLI, and a mock script for demos.
4. **Score.** `src/repurposer/moments.py` slides a window across the whole timeline and scores each position: 40% loudness, 20% speech density (how little dead air), 26% hook phrases, 14% fit to the target length. Intro and outro are penalised. Selection is non-maximum suppression with a minimum gap, so two clips never overlap and never sit on top of each other.
5. **Caption.** `src/repurposer/captions.py` splits each transcript segment into caption-sized chunks, wraps them to at most two lines by visual width (Arabic letters are wider than Latin ones), and writes an ASS file. libass shapes the Arabic and FriBidi resolves the direction; a leading right-to-left mark keeps a line that starts with a number laying out correctly.
6. **Render.** `src/repurposer/render.py` fits the source to full width, fills the rest with a blurred copy of the same frame, burns the captions in, normalises loudness to -16 LUFS, and encodes H.264 with `+faststart` for direct upload.

```
src/repurposer/
  cli.py          argument parsing, three subcommands
  pipeline.py     the run: probe -> listen -> choose -> cut -> caption -> report
  audio.py        ffmpeg/ffprobe wrappers, loudness curve
  transcript.py   SRT/VTT/JSON parsing, Whisper API, local whisper, mock
  moments.py      scoring and non-maximum suppression
  captions.py     caption chunking and ASS generation
  arabic.py       normalisation, width-aware wrapping, RTL marks
  render.py       the ffmpeg filter graph
  report.py       report.md and moments.json
  demo.py         the synthetic 90-second episode used by `demo`
```

## Quickstart

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
python -m repurposer demo
```

That builds a 90-second synthetic episode and repurposes it. No API key, no input file, no network. If you would rather not install anything, `PYTHONPATH=src python3 -m repurposer demo` does the same thing. For your own video:

```bash
python -m repurposer repurpose --input episode.mp4 --transcript episode.srt --top 4 --duration 25
```

Requires Python 3.10+ and ffmpeg on `PATH` (`brew install ffmpeg`, `sudo apt install ffmpeg`, or `choco install ffmpeg`).

## Runs without keys

With no `OPENAI_API_KEY` set, the transcriber falls back to mock mode: the pipeline still measures the real audio, still scores real windows, still cuts, crops and burns captions, but the caption text comes from the bundled Egyptian-Arabic demo script instead of the audio. Every report says so in one line, so nobody mistakes a demo run for a real transcript. To go live, set `OPENAI_API_KEY` in `.env` (or install the `whisper` CLI and set `REPURPOSER_TRANSCRIBER=local-whisper`), or pass `--transcript` with a subtitle file you already have.

## Business value

The buyer is a content agency, a podcast producer, or an in-house marketing team that already publishes long videos and wants shorts without hiring more editors. What it saves is editor hours: a six-short batch that takes two to three hours by hand runs in a few minutes of CPU, and the `.ass` files stay editable so a human still does the final polish. For an agency billing per batch, the margin on the same deliverable goes up; for a team that never had the budget for an editor, the shorts simply start existing. It also removes the part most tools get wrong: Arabic captions that are unshaped, left-aligned or split mid-word, which is exactly what makes a brand look careless in front of an Arabic-speaking audience.

## النسخة العربية

**المشكلة:** الفيديو الطويل فيه من ٦ لـ ٨ لحظات تستاهل النشر، بس اختيارها وتقطيعها وعمل الكابشن بياخد من ٢٠ لـ ٣٠ دقيقة للمقطع الواحد. يعني دفعة من ٦ مقاطع بتاكل من محرر شاطر من ساعتين لتلات ساعات كل أسبوع، وعشان كده أغلب الفرق بتسيب الفكرة كلها.

**بيعمل إيه:** بيقرا الصوت ويحسب مستوى الطاقة في كل لحظة، وبيجيب الترانسكريبت (أو بيعمله لوحده بـ Whisper)، ويختار أقوى اللحظات على أساس الصوت وكثافة الكلام وجُمل الجذب زي "أكبر غلطة" والأرقام والأسئلة. بعد كده بيقطع ويحوّل المقاس لـ ١٠٨٠×١٩٢٠ ويحرق الكابشن العربي متشكّل صح ومن اليمين للشمال وفي مكانه فوق واجهة التطبيق.

**بيشتغل من غير مفاتيح:** من غير `OPENAI_API_KEY` البرنامج بيشتغل في وضع تجريبي: بيحلل الصوت الحقيقي ويقطع فعلاً، بس نص الكابشن بييجي من سكربت عربي جاهز، والتقرير بيقول ده بصراحة. تحط المفتاح أو تمرر ملف ترجمة وخلاص.

**قيمته للبيزنس:** اللي بيدفع وكالة محتوى أو فريق تسويق عنده فيديوهات طويلة وعايز شورتس من غير ما يوظف محررين زيادة. اللي بيتوفّر هو ساعات المحرر، والكابشن العربي المتشكّل صح هو الفرق بين براند شكله محترف وبراند شكله مستعجل.

## License

MIT - see [LICENSE](LICENSE).
