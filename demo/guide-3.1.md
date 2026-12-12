# H3 Audio Retake Studio 3.1

English guide to the local ComfyUI studio. The original interface, generated voices, masks and repair outputs are shown with render waits removed. Audio retakes use H3. The tutorial narration uses Kokoro. The eight-frame picture adjustment was made in an editor.

## Chapters

- **00:00**  Choosing a repair
- **00:36**  Installation and models
- **02:25**  Select a line
- **03:28**  Sync review
- **04:44**  Delay and drift
- **05:54**  Audio takes
- **08:21**  Choose and track a face
- **09:31**  Mask and reference
- **10:54**  Compare lip repairs
- **12:10**  Joint and voice retakes
- **13:32**  Sound effects
- **14:08**  Separate tracks
- **15:02**  Turns and projects
- **15:35**  Export and quality checks

## 00:00 · Choosing a repair

**00:00 · Watch the chin**

Watch the man on the right. His lips close, but his jaw stays down. A timing score can easily miss that. In H3 Audio Retake Studio, we'll find the problem, compare two repairs, and make the call with our eyes and ears.


*00:14 — First take*


*00:17 — Same sound, picture realigned*

**00:21 · Choose what to repair**

First, decide what you want to keep. If every sound is late, move the soundtrack. If the words are wrong, replace the line. If you like the sound but one face is out of sync, work on that face. We'll walk through all three, plus sound effects and mixing.


## 00:36 · Installation and models

**00:36 · Install the studio**

Start with a working local ComfyUI installation. Stop it, open the custom nodes folder, and clone the repository shown here. You can also unpack the code archive there. Check that the studio folder contains the Python entry file directly, without a second folder nested inside.

**00:53 · Add the node packs**

Install the three companion packs shown on screen. Motion Context supplies the audio and video tools. Face Refine tracks and blends the face. Video Helper Suite reads frames at the right times. Install each pack's requirements in the Python environment that runs ComfyUI.

**01:10 · Check the environment**

Install FFmpeg and FFprobe, then check both version commands in a terminal. The studio also uses OpenCV and NumPy. Restart ComfyUI, open the local address on screen, and check the connection. If you use another port, change the number in the address.

**01:30 · Select five models**

Open H3 model setup. Choose your H3 reference model, the Pika H3 Flex LoRA, and the matching Qwen text encoder. The last two fields need different files, one autoencoder for video and one for audio. Refresh the list if you added files. A blank field needs attention before generation.

**01:49 · Optional analysis tools**

You can edit by hand without the analysis models. YuNet suggests faces and motion pins. SyncNet estimates timing on a tracked face. Check Oxford's research terms before using those weights. Local Silero detects speech. Without it, the studio estimates boundaries from audio energy.

**02:08 · What each tool unlocks**

Whisper provides transcripts and word checks. Mel-Band RoFormer separates voices from the rest of the mix. A local Ollama vision model can suggest sound effects. The studio doesn't bundle those weights. If a button fails, first check the model used by that particular operation.


## 02:25 · Select a line

**02:25 · Load a shot**

Open a video with sound, or an audio file for a voice edit. The preview shows the picture, the waveform shows time, and the two work areas below handle takes and repairs. A silent video can also be used for sound design.

**02:39 · Find one line**

Drag across one line. Keep a little space on each side so you can hear the breath and the final consonant. Play the selection. Drag the edges to refine it, or zoom to the selection for a closer look. You can go up to thirty two times magnification.

**02:54 · Place the boundaries**

For a precise edit, type the in and out times in seconds. Use the step menu to move either edge by one, ten, or a hundred milliseconds, or by one frame at twenty four frames per second. Snap edges to pauses looks for a quieter point within a hundred and twenty milliseconds.

**03:12 · Select by word**

For a longer conversation, set the language and click Transcribe. Click the first word, then hold Shift and click the last one. Check the selection and correct the text in Words to speak. Short noises sometimes turn into imaginary words. Listen before you edit.


## 03:28 · Sync review

**03:28 · Find cuts and speech**

Open Sync review, choose Dialogue, and scan the video. The first pass finds cuts and possible lines. The second looks at eligible faces. You can stop after the current line. A scan only adds suggestions, so it's safe to explore.

**03:43 · Read the markers**

Click a line to select it. Only issues narrows the list. An uncertain result means the studio couldn't get a stable reading. A speaker suggestion points to a face in this shot. It doesn't establish who that person is in another shot.

**03:57 · Stay inside one shot**

Keep each lip repair inside one shot, about seven seconds or less. If a line crosses a cut, use End at cut. Keep the sound continuous and inspect each side separately. For long footage, split the source first. These are the scan limits.

**04:12 · Review a singer**

For singing, split the tracks first. Scan the isolated voice, mark the singer yourself, then check the selection. Listen through the highlighted regions. The detector bridges short gaps to keep sustained vowels together, but a soft breath can still be missed. Leave room around the note.

**04:29 · Review animation by eye**

For animation, use the markers to find the cuts and sound. Pick the character manually. Timing scores trained on human speech are disabled here. Step through the poses and check whether the mouth closes on sounds like M, B, and P.


## 04:44 · Delay and drift

**04:44 · Measure before you move**

Here, I deliberately delayed the sound by a quarter of a second. The suggested correction is a little larger. Estimates come in forty millisecond steps and change with the selected range. Check several clear events before shifting the entire mix.

**04:59 · Correct a constant delay**

Fill audio delay copies the suggestion into the delay panel and turns off drift. It doesn't export anything. For this known delay, I'll enter minus two hundred and fifty milliseconds. Negative moves sound earlier. Positive moves it later. Build a preview.


*05:16 — Sound delayed by 250 ms*


*05:19 — Audio advanced by 250 ms*

**05:22 · Correct steady drift**

If the beginning is aligned but the end is late, turn on steady drift. Enter zero at the start and, for example, minus a hundred and fifty at the end. Those values describe the entire video. A sudden jump at one cut needs its own edit.

**05:37 · Check the whole timeline**

Check the first and last three seconds, then play a line in the middle. Changing a value invalidates the preview. Download the MP4 when it sounds right. This path copies a compatible picture stream and adjusts the original sound. It ignores retakes and mixer settings.


## 05:54 · Audio takes

**05:54 · Start a dialogue turn**

Now let's change the performance. Select a line and name the speaker. If you want to keep the setup, add the selected passage before typing the new words or tracking the face. Opening a turn loads its own fields. Reuse the label for the same speaker.

**06:09 · Write the replacement**

Under Audio takes, open Generate. Type exactly what the actor should say. Choose the spoken language and check the length warning. A short phrase in a long window can invite extra speech. Tighten the selection or rewrite the line to fit.

**06:24 · Direct the voice**

Choose an acting preset, then adjust the intensity. I'll start with a hesitant read and soften it. You can edit the direction and save it as a new preset in this browser. The setting is a request to the model. A strong reference or nearby dialogue may outweigh it.

**06:40 · Listen to the reference**

If you have permission to use a voice sample, load a clean recording of one person. Listen for laughter, music, or another voice. Those details can carry into a take. Remove a distracting sample. Expand the prompt to see what the model will receive.

**06:55 · Control the prompt**

Typing in the final prompt stops automatic updates. Rebuild from fields replaces those manual edits. Copy anything you want to keep before rebuilding. Set the seed and take count, then generate. Hold the seed steady when comparing a change in direction.

**07:10 · Hear two generated takes**

For this example, I changed the ending of the sandwich line and generated three takes. Listen to the first two. Both have the same words, but the stress on the word sandwich changes. Listen for the last consonant in chance, too.


*07:25 — Seed 42*


*07:28 — Seed 43*

**07:31 · Use a custom audio graph**

If you already have an audio workflow, export it from ComfyUI in API format. Load the JSON here. Map the prompt and seed to their node numbers and input names. Map duration if the workflow uses it. Include a saved audio output, and configure any custom voice reference in that graph.

**07:50 · Import and audition**

You can also import recordings. Here are two versions of the same line. Listen to the words, the emotion, and the space around each voice. Select the take you want. Preview it with the picture. The original soundtrack is muted for that preview.

**08:05 · Fit the take**

Take start skips silence at the beginning of the recording. It doesn't move your selection. A short take leaves silence at the end. Use a short crossfade to soften the join at export. In an unsplit mix, replacing a line also replaces the background during that interval.


## 08:21 · Choose and track a face

**08:21 · Choose the audio source**

To make the face follow that recording, choose Lip-sync a chosen take. For our original example, the words already sound right. I'll choose Fix lips to original audio. This route needs no new take. Clear unrelated words, or enter the line you actually hear.

**08:37 · Guide the mouth**

Start with the original soundtrack and zero mouth timing. For a busy mix, the isolated voices can give H3 a cleaner guide. If the lips move early, try a small positive shift, around forty two milliseconds. This changes what H3 hears on the next render. It never moves the exported soundtrack.

**08:56 · Pick the speaker**

Select one continuous shot. Click Choose speaker, then click inside the right face on the first frame. If the scan already found a face, you can accept that suggestion instead. Use the alternate detector for a difficult stylized face. Track again after changing the detector.

**09:13 · Follow the right face**

Play the tracked face all the way through. Green shows a detection. Red marks an interpolated position. Look for a switch to the other person, a jump during a head turn, or a missing face. If the crop slips, shorten the passage and track again.


*09:28 — Tracking review*


## 09:31 · Mask and reference

**09:31 · Draw the repair area**

Draw an oval around the lips. Allow room for the corners and the lower lip when the mouth opens. Mouth keeps the edit small. Lower face gives the jaw more room. Full face can change the eyes and expression, so use it only when the shot needs that much freedom.

**09:47 · Follow a moving mouth**

The crop follows the head. Your oval still needs to follow the mouth inside it. Pin it here, scrub forward, and redraw it where the mouth moves. The studio interpolates position and size between pins and holds the outer positions. Remove a bad pin or return to a fixed oval.

**10:04 · Suggest and check pins**

On a clear frame, start from a fixed oval and ask YuNet to suggest motion pins. It follows the mouth corners and keeps the size you drew. Watch the entire path. Undo the suggestion before editing, or adjust the individual pins by hand.

**10:19 · Protect the expression**

Scrub to a sharp frame where the face looks right and use it as the reference. Otherwise the first tracked frame is used. Start with moderate denoise. A lower value preserves more of the original motion. A higher value may change the face. The six step schedule rounds this setting to whole steps.

**10:37 · Blend into the shot**

Softness blends the edge of the mask. Too much can affect the chin. Face color match brings the crop closer to the source colors. Compare one change at a time. Choose one to four lip variants. Each additional seed runs another job. Stop after this render keeps the current job running.


## 10:54 · Compare lip repairs

**10:54 · Compare the results**

Here are two real H3 renders. The studio measures both against the same sound and face path. It sorts by remaining timing error, then by audiovisual distance at zero shift. An uncertain take stays available. A smaller number can't tell you whether the face still looks right.

**11:12 · Inspect the chin**

Click an inspection frame, zoom in, and step back one frame. Toggle Original and Variant. See how the lips close while the chin stays down? The mask editor counts from zero, and this player starts at one. Use the player number when reporting a problem.

**11:27 · Keep the natural movement**

For this constant offset I had spare frames from the same shot. In an editor, I started the picture eight frames earlier and kept the soundtrack untouched. That delays the whole picture by a third of a second. Listen to the two versions again. Look at the chin as the lips meet.


*11:43 — First H3 take*


*11:47 — Picture realigned in the edit*


*11:50 — Realignment plus a lighter H3 pass*

**11:54 · Make the final choice**

I prefer the realigned shot here. The lighter H3 pass still changes the teeth. For a local repair, click Use this variant before you leave the turn. Playing a different take or measuring again won't replace your choice. Only the accepted repair stays with the saved turn.


## 12:10 · Joint and voice retakes

**12:10 · Replace voice and mouth**

What if both the words and the mouth need to change? Choose Joint retake. Select just the line, enter the new words, track the speaker, and draw the mask. H3 uses the surrounding shot as context and regenerates voice and mouth together.

**12:25 · Leave enough context**

Give this mode at least about five seconds of source footage. Keep the replacement close to the original length. Edge fade extends the edit around the line, so shorten it between tightly spaced words. Face direction can only change pixels inside your mask. Check for movement after the voice stops.

**12:43 · Keep the picture**

Choose Voice only when the picture is already right. Tracking is optional here. For a narrator or someone outside the frame, choose Off-screen voice. Keep original ambience if it's useful. If background noise is the problem, bringing back that ambience can bring the noise back too.

**13:00 · Control the delivery**

Free acting hides surrounding speech from the model. A weaker reference gives the performance more freedom. Try several variations and set the language for the word check. Whisper scores how closely the words match. It can't tell you whether the voice, emotion, or lip movement is convincing.

**13:17 · Match the level**

Match level targets nearby speech, within six decibels. Retake gain lets you fine tune the balance at export. Listen across both boundaries. A clean line can still sound pasted in if the room tone drops or the level jumps.


## 13:32 · Sound effects

**13:32 · Rebuild the sound**

For a missing or damaged effects track, choose Redo the SFX. This selects the whole clip. Drag a shorter passage for one sound. A pass handles about fifteen seconds, including silent video. No face mask is needed. Leave the description empty for natural shot sound, or describe the action.

**13:51 · Describe what you hear**

Try two soft taps followed by a paper wrapper rustling. For a first draft, Suggest from the video asks a local vision model to look at the shot. Remove invented details. Keep the original voices if you're changing only the sounds underneath them. Then render and listen.


## 14:08 · Separate tracks

**14:08 · Separate dialogue and effects**

For finer control, split into voices and sound. Music and effects share the Sound track. At zero decibels, the two tracks add back to the original. Here's the full mix, then the voices, then the sound on its own. Listen for the two taps before the question.


*14:23 — Full mix*


*14:27 — Voices only*


*14:30 — Sound only*

**14:33 · Balance the two tracks**

M mutes a track. S solos it. Listen to both sides of the split. A laugh, a shout, or a bit of speech may leak into the other track. Adjust the levels, then use Hear the source to compare at a similar volume.

**14:46 · Replace just one layer**

Select a passage and choose Redo the voice here, or Redo the sound here. A voice and an effect can overlap on separate tracks. Two edits on the same track cannot. With tracks open, the mixer replaces the separate options for keeping ambience or voices.


## 15:02 · Turns and projects

**15:02 · Organize several lines**

You can keep up to eight turns. For each one, check the speaker label, timing, mode, text, and reference. Open each turn to inspect its own settings. The thumbnail helps you catch a wrong face before rendering a batch.

**15:16 · Render and restore**

Render all turns processes missing repairs in sequence. Batch mode makes one lip variant per turn. Stop after this turn lets the current job finish. The current project saves inside this browser. Use Restore after a reload. Clearing site data removes that copy, so keep important exports separately.


## 15:35 · Export and quality checks

**15:35 · Export the right file**

Download selected take gives you the recording alone. Export repaired audio replaces the interval. Use the full video export when you want the picture as well. Export with original audio keeps the source soundtrack for one lip repair. Compatible audio streams can be copied directly.

**15:52 · Export the mix**

With tracks open, Export mix includes levels, mute, and solo. Clear any accidental solo first. Download tracks saves both edited WAV files at full level. To export several turns, check that every turn is ready. Open tracks also affect that export.

**16:09 · Check the finished file**

If the whole frame changes color at a cut, try the optional color correction and compare again. Download the ComfyUI workflow if you need to repeat a render. It refers to local inputs and models. Keep those with your project. The on-screen folders show where the studio writes its files.

**16:27 · Watch one last time**

Play the exported file from the start. Check the first and last words, the silence between them, the chin, and the cut back to the original shot. If the scene already works with a simple timing adjustment, keep that version. That's the one I'd use here.

## Setup and additional reading

- [Studio, installation and dependencies](https://github.com/Nebuluss/H3-AudioRetake-studio#install)
- [SyncNet research terms and citation](https://www.robots.ox.ac.uk/~vgg/software/lipsync/)
- [Kokoro ONNX](https://github.com/thewh1teagle/kokoro-onnx)
