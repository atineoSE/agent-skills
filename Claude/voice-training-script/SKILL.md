---
name: voice-training-script
description: Write a single-voice training script for voice-to-voice or TTS models in a given language and topic — adapts a Wikipedia article into a Socratic monologue with ElevenLabs v4 audio tags. Use when the user wants text to record or synthesize for training or cloning a voice, needs varied intonation and emotion from one speaker, or asks for a long read-aloud script in a specific language or accent.
version: 1.0.0
user-invocable: true
---

# Voice training script from Wikipedia

Produces a script for one speaker, ready for text-to-speech. It is used to record or generate audio for training a voice-to-voice model. The script turns a Wikipedia article into a Socratic monologue: the narrator asks questions and answers them. That gives varied intonation and emotion while keeping one consistent voice.

## Inputs

Ask only for what's missing:
- **Language**, plus the variant or accent if it matters (for example, Castilian Spanish vs. Latin American Spanish, or British vs. American English). The variant decides how the audience is addressed and which vocabulary to use.
- **Domain or topic** (for example, "astrology" or "volcanoes"). This becomes the Wikipedia article.
- **Target length in minutes.** Default: 20.
- **TTS engine.** Default: ElevenLabs Eleven v4 with audio tags. If the engine doesn't support tags, also deliver a plain version.

## Steps

### 1. Fetch the article
- Use WebFetch on `https://<lang>.wikipedia.org/wiki/<Title>`, in the target language's own Wikipedia, not a translation. If you don't know the exact title, use WebSearch to find it first.
- Ask the fetch prompt for a detailed, structured summary: definition, etymology, history with dates and names, key concepts, variants or types, criticism or debate, surprising facts and figures. Long articles get truncated, so if important sections are missing, fetch again and ask only for those sections.
- Note the licence: Wikipedia text is CC BY-SA 4.0. The script is an adaptation, so it must carry the same licence, with attribution.

### 2. Plan the arc
Aim for 8–12 movements, for example:
- a hook with a relatable question
- what the topic is
- etymology or a curiosity
- history in stages
- how it works or key concepts
- variants around the world
- the central question or debate, with evidence
- objections and replies
- why it matters to people
- a summary of what was learned
- a light, callback-style closing line

The narrator should be fair and curious, never mocking.

### 3. Write the monologue
Write it in your own words. Never copy Wikipedia sentences.
- **Length:** at roughly 150–165 words per minute, 20 minutes is about 3,200–3,500 spoken words.
- **Socratic structure:** pose a question, pause, then answer it. Include questions put to the audience ("Imagine…", "What would you do?"), objections the narrator raises against itself, and short punchy answers ("No.", "Exactly.").
- **Address:** match the variant (for example, *vosotros* for Castilian Spanish), and use regional vocabulary.
- **Spoken-text normalisation:** write every number, date, percentage, unit and ordinal out in words. Expand all abbreviations. Leave out URLs, symbols (°, %, &) and parentheses. Write foreign names the way they should be said.
- **Variety targets** (check them in step 5):
  - about 20–30% of sentences are questions
  - at least 15 exclamations
  - sentence length ranges from 1–3 words up to 30+ words, with many under 5 words
  - a mix of explanation, storytelling, humour, suspense, a sad or serious moment, and a warm close
- Give the script one or two quoted lines said in a different voice (for example, a mock horoscope or a proclamation), plus a few lists. These produce list intonation and contrasting delivery.
- No headings, speaker labels or stage directions as plain text. Everything in the file is read aloud.

### 4. Add ElevenLabs v4 audio tags
- Write the tags in English, in square brackets, placed right before the phrase they affect. Aim for about one tag every 25–35 words: roughly 100–130 tags for 20 minutes.
- Use 30 or more distinct tags across these groups:
  - **Emotion:** [curious], [thoughtful], [excited], [surprised], [amused], [sarcastic], [mischievously], [sad], [somber], [appalled], [warmly], [serious].
  - **Delivery:** [whispers], [softly, reflective], [lowering voice, confiding], [slowly, with weight], [rising, inspired], [storytelling tone], [calm, explanatory], [mock-solemn voice].
  - **Non-verbal:** [laughs], [chuckles], [sighs], [short pause], [long pause].
- Put the tags where the text already carries that emotion. Don't let a tag contradict the line.
- Only use tags that describe sound. No visual or physical tags such as [smiling], [pointing] or [raising a finger], and no music or sound effects.
- Don't use SSML `<break>` tags; v4 doesn't support them. Use ellipses (…) for pauses and weight.
- Use CAPITALS for emphasis on single words only, about 5–10 times in the whole script.
- Fit the tags to a lecturer's voice: whispers and laughs, yes; sustained shouting, no.

### 5. Verify
Run a quick script on the files and fix anything that misses a target:
- Spoken word count, with tags stripped, against the target length.
- Number of sentences, questions and exclamations, and minimum and maximum sentence length.
- Total tags and distinct tags. No non-auditory tags and no `<break>`.
- No digits, `%`, `°` or common abbreviations left in the text: `grep -nE '[0-9%°]|\b(Dr|Sr|Sra|etc|EE\.UU)\.'`.

### 6. Deliver
- Write both files to the current directory, or to a path the user names:
  - `<topic>_<lang>_v4.txt`: the tagged script, with no attribution line, so it isn't read aloud.
  - `<topic>_<lang>.txt`: the same text with the tags stripped, for engines without tags or for a human reader.
- In the reply, give the file paths, the estimated minutes and character count, and note that you should split generation by paragraphs if the plan limits characters per request. Include the attribution line to keep wherever the text is published: "Adapted from the Wikipedia article '<Title>' (<lang>), CC BY-SA 4.0."

## Optional supplement
If the user wants maximum coverage for voice conversion, suggest adding about 5 minutes of phonetically balanced sentences in the target language. For Spanish, use the Sharvard corpus. For English, use the Harvard sentences or CMU Arctic. Also suggest a short set of lines with strong emotion: anger, fear, joy and whispering.
