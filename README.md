# OPD Scribe

A doctor scribe for a busy Indian OPD: record a consultation, get a structured
clinical note with the transcript turn behind every line, check it, attest it,
print the Rx.

Built for the Progent Forward Deployed Engineer assignment.

## What it does

1. Capture. Record on the phone or laptop microphone, upload a file, paste a
   transcript, or pick one of eight scripted consultations.
2. Transcribe. Whisper large-v3-turbo on Groq. A cheap model pass labels who is
   speaking: doctor, patient, or an attendant answering for the patient.
3. Draft. One schema-constrained model call writes the note in English, with the
   transcript turn numbers behind every line.
4. Check. The server attaches the quoted turn, then checks the arithmetic: does
   every number in a line appear in those turns, is the drug in the local
   lexicon, does its class collide with a recorded allergy. Failures go to a
   "needs your confirmation" tray, never silently into the note, and a
   drug-allergy conflict blocks attestation.
5. Output. Copy for an EMR, print an Rx with the doctor's registration number,
   or export a FHIR Composition shaped after ABDM's OPConsultRecord profile.

## Run it locally

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
echo 'GROQ_API_KEY=your_key' > .env
set -a; . ./.env; set +a
LOCAL_STATIC=1 uvicorn api.index:app --port 8000
# open http://127.0.0.1:8000
```

`LOCAL_STATIC=1` makes the app serve `public/` itself. On Vercel the CDN serves
`public/` and only `/api/index` reaches the function.

## Deploy (Vercel, free tier)

```bash
vercel link --project opd-scribe
vercel env add GROQ_API_KEY production     # paste the key at the prompt
vercel deploy --prod
```

One function, one endpoint: the operation travels in the JSON body
(`{"op": "config"}`, `{"op": "note", ...}`) because serverless platforms route a
function by its file path. Audio posts as multipart with `op=transcribe`.

## Evaluation

```bash
python3 eval/run_eval.py            # runs whatever cases are missing
python3 eval/run_eval.py --ids knee_pain
```

Eight scripted Hinglish consultations, each with a gold note. Scores are field
recall by term matching, unsupported lines, note latency and cost per
consultation. The free Groq tier is 8,000 tokens a minute, so the bench paces
itself between cases.

## Add a test case

```bash
python3 eval/add_case.py kidney_stone "Kidney stone" --transcript stone.txt   # or --audio stone.mp3
# check the turns in app/data/consults/kidney_stone.json and fill in "gold" by hand
python3 eval/update.py      # scores it and rebuilds api/core/data_bundle.py
vercel deploy --prod
```

Cases are published with the app, so use made-up consultations only. An audio
case is scored from its corrected transcript, so speech recognition is not
measured. Attested notes from pastes, uploads and recordings also appear on the
Evaluation tab of the browser that made them. If a doctor's answer key was
typed in, they are scored and listed in the table there too.

## Layout

```
api/index.py         the ASGI app and the single dispatch endpoint
api/core/pipeline.py transcription, speaker labelling, note drafting, checks
api/core/schema.py   the note model and the JSON schema sent to the model
api/core/lexicon.py  ~150 Indian brand names, their class, allergy matching
api/core/data_bundle.py  the scripted consultations and eval results
public/              the page
eval/run_eval.py     the bench
app/                 the same consultations as files, for local runs
```

## Limits, stated

- Demo consultations run from transcripts; the recogniser is demonstrated with
  the microphone, not benchmarked.
- The lexicon is ~150 drugs, not a formulary, and it flags unknown names rather
  than correcting them.
- No EMR, ABHA or FHIR validation; the export is shaped after the profile.
- Attested consultations can be shared between visitors: connect an Upstash Redis
  database (`KV_REST_API_URL`, `KV_REST_API_TOKEN`). There is no sign-in: anyone
  with the link can read, add and delete entries, so use synthetic patients only.
  Without a database the list stays in each browser.
- Drafting is stateless: the browser holds the consultation, the server keeps
  nothing.
- Synthetic patients only. No real patient data anywhere.
