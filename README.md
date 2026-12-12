# H3 Audio Retake Studio

A local, browser-based audio and lip-sync repair studio for ComfyUI and MiniMax H3. Select a passage on a waveform, make or import speech takes, mark the speaker and mouth, compare a repair, and export the full video. The interface orchestrates ComfyUI jobs; you do not need to wire separate graphs for each operation.

> **Early experimental software.** Check the generated words, voice, face tracking, lip-sync, transitions and colors. The model may change a face or produce artifacts.

## Studio 3.1 video guide

[![Frame 37. The first H3 take and the original motion side by side. Look at the chin as the lips close.](demo/guide-3.1.jpg)](https://github.com/Nebuluss/H3-AudioRetake-studio/releases/download/v3.1.0/H3-Audio-Retake-Studio-3.1-English-Guide.mp4)

**[Download the English walkthrough](https://github.com/Nebuluss/H3-AudioRetake-studio/releases/download/v3.1.0/H3-Audio-Retake-Studio-3.1-English-Guide.mp4)** · 16 min 42 s · 1080p · 14 chapters · 177 MB

[Read the timestamped transcript](demo/guide-3.1.md) · [Download English subtitles](https://github.com/Nebuluss/H3-AudioRetake-studio/releases/download/v3.1.0/H3-Audio-Retake-Studio-3.1-English-Guide.srt) · [Get Studio 3.1](https://github.com/Nebuluss/H3-AudioRetake-studio/releases/tag/v3.1.0)

Start at **11:12** to see how to inspect frame 37. The lips close while the chin stays down. At **11:43**, compare three versions with the same soundtrack. The guide shows when to keep the original picture, when to move the audio and when to regenerate a mouth.

The video includes English narration and optional captions. The examples use real Studio renders with the waiting time cut out. The eight-frame picture adjustment was made in a separate video editor.

<details>
<summary>All 14 chapters</summary>

| Start | Topic | Start | Topic |
| --- | --- | --- | --- |
| 00:00 | Choosing a repair | 09:31 | Mask and reference |
| 00:36 | Installation and models | 10:54 | Compare lip repairs |
| 02:25 | Select a line | 12:10 | Joint and voice retakes |
| 03:28 | Sync review | 13:32 | Sound effects |
| 04:44 | Delay and drift | 14:08 | Separate tracks |
| 05:54 | Audio takes | 15:02 | Turns and projects |
| 08:21 | Choose and track a face | 15:35 | Export and quality checks |

</details>

## Demo

<details>
<summary>Earlier studio demos</summary>

[Watch the narrated studio presentation](https://github.com/Nebuluss/H3-AudioRetake-studio/raw/refs/heads/main/demo/H3_Audio_Retake_Studio_presentation_narrated.mp4) (4 minutes). It walks through the interface, retake modes, sound and track retakes, and example results.

[Watch the studio walkthrough and edited cyclops scene](https://github.com/Nebuluss/H3-AudioRetake-studio/raw/refs/heads/main/demo/studio-walkthrough.mp4). The walkthrough shows actual interface captures followed by a generated dialogue edit. The longer final passage in this example was rendered with a custom ComfyUI workflow and assembled in Tesseract; the studio currently limits individual lip repairs to about seven seconds.

</details>

## AI coding agents

[AGENTS.md](AGENTS.md) explains the current workflow, limitations, troubleshooting, research and safe testing for coding agents. Claude can also discover [CLAUDE.md](CLAUDE.md).

## Install

1. Install and start an up-to-date [ComfyUI](https://github.com/comfyanonymous/ComfyUI) with a working MiniMax H3 setup. This version is tested locally, with ComfyUI and the browser on the same machine.
2. Clone [this repository](https://github.com/Nebuluss/H3-AudioRetake-studio) into `ComfyUI/custom_nodes`:

   ```bash
   cd ComfyUI/custom_nodes
   git clone https://github.com/Nebuluss/H3-AudioRetake-studio.git
   ```

   Install these ComfyUI node packs and their dependencies as directed by their authors:
   - [ComfyUI-H3-Motion-Context-MultiRef](https://github.com/seitanism/ComfyUI-H3-Motion-Context-MultiRef)
   - [ComfyUI-H3-FaceRefine](https://github.com/Carasibana/ComfyUI-H3-FaceRefine)
   - [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite)
3. Install FFmpeg and FFprobe and make both available on the ComfyUI process PATH. Face tracking and optional export color matching also need OpenCV and NumPy in ComfyUI's Python environment; install FaceRefine's requirements there. The face detector may download its weights on first use.
4. Install compatible H3 Ref2VA, Qwen H3 text encoder, H3 video/audio VAEs and a **Pika H3 Flex Ref2VA** LoRA in their appropriate ComfyUI model folders. Open the studio's **H3 model setup** to choose the actual filenames. The app does not include or automatically download models. Check their separate terms before use.
5. Restart ComfyUI and open **http://127.0.0.1:8188/audio-retake/**. If ComfyUI uses a different port, use that port instead. A separate studio server is not required.

The Pika sampler node bundled here follows an experimental six-step ComfyUI schedule. It does not include the Pika weights or claim exact parity with Pika's original inference code. See [Pika H3 Flex](https://huggingface.co/Pika-Labs/Pika-H3-Flex) and its model license. ComfyUI, the other node packs, their dependencies and model weights are independent projects with their own licenses.

## Choose the repair

| Symptom | Control | Result |
| --- | --- | --- |
| The whole mix is early or late | **Fix audio delay or drift** | Shifts the first soundtrack and copies picture packets. No model or tracking. |
| Sound starts aligned and drifts steadily | **Delay changes steadily over time** | Adjusts audio tempo between two manual corrections and copies the picture. |
| The words and mix are right but one mouth is wrong | **Fix lips to original audio** | H3 repairs a tracked region. The dedicated export uses the first audio stream of the original file. |
| You already have a different recording | **Lip-sync a chosen take** | The take drives the repair and replaces the selected audio. |
| Speech needs replacing but the face is fine | **Voice only** | Regenerates speech and tries to copy the picture. |

After updating, restart ComfyUI for the new routes and **Audio Retake - Mouth Path** node. Refresh the studio tab. Use a recent VideoHelperSuite with `VHS_LoadVideoFFmpegPath`. Re-track older saved passages before rendering again.

### Review a video before repairing it

Open **Sync review**, choose a profile and click **Scan video**. The waveform shows cuts, possible lines, issues and protected regions. Click a line to select it. **Only issues** filters the list. Review short pauses, quick changes of speaker and dissolves by ear and eye. A detected line is a window of sound, not a transcript. Scanning does not edit your project or start an H3 job.

| Profile | How to review |
|---|---|
| Dialogue | The scan checks eligible lines for a visible speaker and an estimated timing correction. The suggestion applies to one shot with one or two faces. **Use this face** places a point for tracking. Check it before rendering. If uncertain, select the face yourself and click **Check selection**. |
| Singing | Split tracks first for a clearer read of the original **Voices** stem. The scan joins short gaps up to 320 ms and highlights continuing vocal energy during speech-detector gaps. Choose the singer manually before **Check selection**. Listen to the beginnings and ends of vowels and breaths. Protection is advisory. Music can mask breaths, and speech-based timing can be unreliable for singing. |
| Animation | Use the cut and sound markers, then choose the target by hand. Compare the drawn mouth shapes, holds and closures visually. Automatic face selection and timing scores are disabled. |

Keep a check within one shot of about seven seconds or less. Use **End at cut** to trim a selection at a detected boundary. Timing is estimated in 40 ms steps. An unreliable result stays unscored. Confidence is not a probability. **Fill audio delay** copies the signed correction into the delay controls. A negative value advances sound. The delay export affects the **whole mix**, so verify several passages before using it. For a single bad mouth, keep the mix and repair the picture.

The local source uploader accepts video files up to 512 MiB. A scan covers up to 10 minutes and 72,000 frames, with up to 256 suggested passages. Split longer sources first. The review runs locally on CPU. **Stop after this line** ends the sequence of face checks after the current one. Repeated checks may leave intermediate files in the local studio folders.

#### Optional analysis models

No automatic model downloads are performed by Sync review. With FFmpeg, FFprobe and NumPy alone, you can scan cuts and audio energy and compare previews manually.

- If installed, the bundled Silero VAD v6 asset in `faster-whisper` with ONNX Runtime provides speech boundaries. Otherwise review the energy-based suggestions manually.
- For face suggestions install OpenCV with `FaceDetectorYN` and place [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) at `ComfyUI/models/opencv_face/face_detection_yunet_2023mar.onnx`.
- Timing also needs a recent PyTorch and the original [SyncNet v2 weights](https://www.robots.ox.ac.uk/~vgg/software/lipsync/data/syncnet_v2.model) at `ComfyUI/models/syncnet/syncnet_v2.model`. See [Oxford's research terms and citation](https://www.robots.ox.ac.uk/~vgg/software/lipsync/) before use. The loader checks SHA-256 `961e8696f888fce4f3f3a6c3d5b3267cf5b343100b238e79b2659bff2c605442` before loading the state dictionary. The weights are not included.

#### Compare lip repairs

1. Add the passage as a turn if you want to save the decision in a project. Track the face and mark the mouth. When repairing lips to the source sound or a chosen audio take, set **Lip variants** to 1–4. Each extra variant runs another H3 job with a different seed. Batch rendering still runs one lip repair per turn.
2. Compare **Original** and the previews at the same playback position. The timing check reuses the source face trajectory and the same target audio across candidates. The smallest absolute residual comes first, then the smaller distance at zero shift. Unscored takes remain available. Look for identity changes, flicker, bad closures and audible cuts even on the first result.
3. For multiple previews, select **Use this variant** before exporting. A single render is selected automatically. Remeasuring or previewing a different take does not change your decision. Save the project after choosing. Only the accepted repair and turn settings persist, so decide before changing inputs, switching turns or reloading. The separate audio and joint retake workflows retain their existing word checks.

**Check the chin as well as the lips.** A close timing score can hide a closed mouth pasted onto a lowered jaw. On a tracked face, the comparator marks up to three large local mouth changes and highlights cases where the lower face stayed close to the source. These inspection points require OpenCV and YuNet. They work without SyncNet. Animation mode relies on manual review.

Click a frame to pause at **Face ×2**, toggle **Original** and **Variant**, then step one frame either side. The analysis samples 25 times per second while previews step at 24 fps. The peak may be a frame away. A flag is a prompt to look closer. You decide which take to keep.

If a constant delay affects the whole shot, correct timing first to preserve the original jaw motion. If the soundtrack must stay fixed, align the picture in your editor using extra frames from the same shot before asking H3 to repair residual errors. A narrow lip mask alone cannot move a jaw that opens at the wrong time.

### Correct delay or steady drift without generation

1. Compare a clear event at the start and end of the video, such as a clap or the release of a closed mouth. Expand **Fix audio delay or drift** under **Retake**. Enter the correction in milliseconds. If sound arrives 250 ms late everywhere, use **−250**. Positive values delay sound. Each value is limited to ±2 seconds. A frame button always means 1/24 s.
2. For steady drift, enable **Delay changes steadily over time**. Use **Start** and **End** for the *whole video*. If the start is in sync and the end is 150 ms late, use **0** and **−150**. The allowed difference is up to 5% of the video duration. FFmpeg adjusts tempo while aiming to preserve pitch. The filter can shift individual attacks slightly. Check music and quiet sections by ear.
3. **Build preview** creates a local MP4 using the first original audio stream, independent of all retakes and mixer settings. Check **First 3 s**, **Last 3 s** and **Play selection** around a middle event. **Download MP4** saves this preview. Changing a value invalidates it.
4. The video must have a known duration and support MP4 stream copy. The sound is trimmed or padded with silence to fit the picture and encoded as AAC. The studio rejects silent exports. Each preview creates a file in the exports directory. An abrupt jump at a cut, an individual speaker out of sync with a correct mix or a different performance needs a local repair.

### Keep the original sound and redraw the mouth

1. Choose **Fix lips to original audio** and select a short passage within one shot. No take, transcription or voice reference is required. Clear unrelated words in the text field. Optional words and language can guide articulation.
2. Start with **Original soundtrack**. For a busy mix, split tracks and choose **Isolated voices** to condition on the original Voices stem before edits, levels or solo. Check that the stem contains the intended line. A visible face does not isolate a speaker.
3. Choose and track the face, then draw the oval. For a mouth that moves within the crop, click **Pin oval here**. Scrub to the next position and redraw. Pinning the first oval starts the path. Review it in playback. Positions and sizes interpolate linearly at 24 fps and hold before the first and after the last pin. Use **Remove pin** or **Use fixed oval** to simplify it. Pins are also available for chosen takes and joint retakes. Add a turn before tracking to keep the setup in the browser project.
4. Render at **Mouth timing** 0 first. If articulation looks early, try a small positive shift, e.g. +42 ms. If it looks late, use a negative value. This shifts only the input to H3 (±500 ms). It requires another render and does not guarantee a precise change in the lips. Review closures, teeth, silence and the mask edges. Compare the original with the repaired passage.
5. **Export with original audio** exports this one picture repair over the original file. It copies AAC, MP3, ALAC, AC-3 or E-AC-3 audio into the MP4 and uses AAC encoding for other decodable formats. The picture is re-encoded. For several picture-only turns with tracks closed, **Export all completed turns** also keeps the source audio. With tracks open, **Export mix** and the multi-turn export include levels and other completed edits. A picture-only turn never inserts another copy of the voice.

**Optional motion pins.** On a clear frame of the tracked speaker, draw a fixed mouth oval. Click **Suggest motion pins** in either lip repair mode. A local CPU pass estimates how the mouth corners move relative to this frame, preserving the oval size. Play the crop, inspect the gaps and redraw at any frame. **Undo suggestion** restores the original oval before further edits. You can always choose **Use fixed oval**. Very short gaps may be interpolated. Multiple faces, jumps or poor coverage can prevent suggestions. Use manual pins on difficult profiles or drawings. The detector cannot judge synchronization.

This option needs an OpenCV build with `FaceDetectorYN` and the [YuNet model from OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) at `ComfyUI/models/opencv_face/face_detection_yunet_2023mar.onnx`. The app does not fetch it. Face selection and review stay manual.

**At a cut.** Select a passage in a single shot. Face tracking and stitching share the same 24 fps pictures, sampled by FFmpeg timestamps. Fractional boundaries are quantized to that grid. The studio holds edge frames to fill H3's 5 + 17n grid and limits the guide to the chosen interval, including after a guide offset. Include a small margin around words when the shot permits it. Only the chosen interval enters the full export. This is separate from Joint retakes, which use surrounding context. Inspect cuts, rotated phone footage and unusual timestamps carefully.

## Make a retake

1. Open your original video or audio and drag over a short interval on the waveform. Drag a selection edge to adjust it, zoom up to 32×, type IN and OUT to the millisecond, nudge them by 1 ms, 10 ms, one frame or 100 ms, or use **Snap edges to pauses**.
2. Enter the words and optionally a voice reference, then generate takes. **Acting preset** fills the acting direction, with an intensity setting; edit the text freely or save your own presets in this browser. Presets are prompt guidance, not measured controls: in tests they changed Generate takes clearly, Free acting modestly, and a normal joint retake barely, because the voice reference and surrounding speech dominate. Generated takes follow the estimated line length, because H3 fills spare time with invented speech when a voice reference is used. The reference player lets you check the recording. You can edit the prompt directly. Alternatively, import a recording.
3. Listen and choose a take. Use **Take start** to skip unwanted leading silence. Audio-only export replaces the selected interval and adds the chosen short fades; a take shorter than the interval leaves silence after it.
4. For lip-sync, open a video, choose the speaker on the first frame, track their face and review the colored tracking box. Draw an oval over the mouth and check it across the passage.
5. Adjust denoise strength, mouth mask softness and face color match. A low denoise may preserve more of the face but weaken lip-sync. The Pika six-step schedule rounds settings to whole steps. Scrub to a clear face frame and select it as the reference; the first tracked frame is the default. A thumbnail shows the selected image here and on each dialogue turn.
6. Render, compare the original and repair, then export the full video. For a selected take, the supplied audio drives lip-sync and is mixed into the export. The optional **Reduce full-frame color jumps** calibration compares repair frames to the source before export. It is experimental, adds processing time, and can fail or change the image on challenging footage; turn it off if it makes a result worse.

### Voice only and off-screen voice (experimental)

**Voice only** repairs speech and keeps the source picture. Export attempts to copy the video stream; if that fails, it falls back to re-encoding. Enter the words, select the passage and render; tracking the face is optional and gives H3 a closer view of the lips. **Off-screen voice** does the same for a speaker outside the frame. **Match level to nearby speech** adjusts the retake by up to 6 dB, and **Free acting** hides the surrounding speech from H3 so the acting direction has more effect. **Variations** renders several seeds and ranks them by how many expected words local Whisper hears. Fill in **Language** for that score: left empty, Whisper detects the language phrase by phrase, so short noises can come out as another language and a correct take can score 0%. Leave **Keep the original ambience** off when the noise is the defect, because the separated background would bring it back. **Transcribe** uses PyTorch, torchaudio, Transformers and a local Hugging Face-format Whisper model folder under `models/whisper` to build a clickable word list; click a word to select it and shift-click to extend. The current project is saved in this browser and can be restored from the header; clearing site data removes it.

### Redo the SFX (experimental)

Choose **Redo the SFX** at the top of the Retake panel to replace the sound of a shot instead of a line. No mask or tracking is needed, and a video with no sound track opens too. The studio selects the whole clip; drag on the waveform to redo one passage instead. H3 keeps the real frames in its video latent and regenerates only the audio, so the export normally copies the source picture unchanged. One pass covers up to about 15 seconds.

Leave **Sound to generate** empty for the natural sound of the shot, or describe what you want. **Suggest from the video** asks a local [Ollama](https://ollama.com) vision model, such as Gemma, to look at frames across the selection and write a prompt for you to edit. It can name things that are not in the shot, so check it. Its wording also sets the level: on a clip with faint ambience, a suggestion that said "gentle" came out about 20 dB quieter than a direct request for strong wind. **Keep the original voices** separates the voices from the source with Mel-Band RoFormer and places the new sound under them. Use **Retake gain** to set the level of the new sound; it applies at export, so you can change it after rendering.

### Tracks (experimental)

**Split into voices and sound** separates the source with Mel-Band RoFormer and opens two tracks under the waveform: **Voices**, and **Sound** for everything else, music included. Sound is the source minus Voices, so at 0 dB the two add back to the source exactly. The separator is built for singing and speech, so laughter or a shout may land on either track; solo each one to check.

- Each track has **M** (mute), **S** (solo) and a level from -24 to +12 dB. Playback follows them live, and **Hear the source** switches back to the original for comparison.
- Select a passage on any waveform, then choose **Redo the sound here** or **Redo the voice here**. The passage opens in the Retake panel and appears on its track when rendered; a retake changes only that track. Sound passages use Redo the SFX, and H3 hears only the Sound track around the passage. Where lips move, H3 can still invent speech; voice separation keeps it out of the new sound. Voice passages use your line mode, or Voice only if you were on Lip-sync.
- Passages can overlap when they are on different tracks: you can redo the sound behind a line and the line itself. Passages on the same track still cannot overlap.
- **Export mix** puts what you hear on the source video, with your levels, Mute and Solo applied, and it works with no retake at all. Joint and multi-turn exports use the tracks too once they are open. The dedicated original-audio export and delay and drift tool always use the source. The picture stays identical unless a passage changed the mouth. **Download tracks** saves both as WAV files at full level, retakes included.

Tracks are saved with the project. Music and effects share the Sound track, because separating them needs another model.

### Joint retake (experimental)

Choose **Joint retake** under Repair mode to replace or add speech inside the shot. H3 regenerates the voice and the mouth in one pass, while the real picture and sound around the interval stay in the latent as context. Select only the words to replace, enter them under **Words to speak**, then track the speaker and draw the mouth mask. A window of at least 124 frames is built around the selection, so the source needs about 5.2 seconds of video. This mode needs a restart of ComfyUI after installation or update for the **Audio Retake - Timed AV Mask** node. The audio mix keeps the source outside the retake before export; the final MP4 is encoded and is not guaranteed to be bit-identical. **Face direction** adds a visible reaction after the line; it can only show inside the mask. **Edge fade** sets how far the regeneration extends beyond the selection; shorten it between close words. Audio edges resolve to about 25 ms and video edges to about 170 ms. Keep the new line close to the original length: a static mask does not stop the mouth if the line ends early inside the interval.

For dialogue, or several separate areas of one clip, add each waveform passage as a turn, up to eight without overlap. Give passages the same speaker label to reuse the voice and acting. **Render all turns** renders whatever is missing in time order; a turn that is not ready is reported and the others still run. Passages can sit close together: when the fades cross, the row says so, and each picture repair stops halfway between the two lines, so check that join. **Export all completed turns** combines them. Choose a variation before leaving a turn. Only the chosen result stays with it. Changing sources during a batch stops further submissions. It does not cancel jobs already sent to ComfyUI. Labels are manual and they do not identify or isolate voices. A completed lip repair can also download its ComfyUI **API-format workflow**. That JSON refers to model names and local input files; it does not package those assets or represent the earlier interactive choices.

## What is preserved

- The original files are never overwritten. Video repairs re-encode the picture, so pixels outside the mask can also differ. Audio mix exports encode the new track.
- Replacing an audio interval replaces everything audible there, including other voices and ambient sound. Use separate stems or a careful external mix when needed.
- Face selection uses FaceRefine detection and tracking, with a manually drawn oval that is fixed to the crop or animated by editable pins. YuNet can suggest those pins from the stabilized crop. It is **not SAM 3.1**, independent lip tracking, or automatic diarization. Inspect the colored tracking preview for switches and missed frames.
- The model can alter the face, even with a face reference, and the replacement may not be perfectly synchronized. The color calibration cannot guarantee continuity.
- Each lip repair is a short single-shot passage (about seven seconds maximum) and should stay within a single camera angle. Browser-supported codecs and the upload limit apply. A project with takes, turns or tracks can be saved in this browser and restored from the header; browser storage limits and clearing site data can remove it. Opening a file alone does not replace the saved project. Downloaded files and ComfyUI output files remain separately.
- The app makes separate ComfyUI jobs for audio, tracking and rendering because the user chooses and reviews results between steps. It is one interface, not one unattended monolithic ComfyUI graph.

## Local data and security

The interface and its export endpoints accept connections only from localhost. ComfyUI itself may have different network settings; this project does not change them. Uploaded source files, voice references, masks and intermediate clips are copied to ComfyUI's `input/AudioRepairStudio` and `output/AudioRepairStudio` folders. Full exports go to `output/AudioRepairStudio/exports`. Remove files you no longer need using your usual file manager. The repository includes the public demonstration video; it does not include voice-reference files, model weights or tokens.

## Project status

This is an early community prototype, tested with a local Windows/NVIDIA setup. Other platforms, model variants, GPUs and unusual frame rates need more testing. Contributions and issue reports with reproducible, shareable examples are welcome.

## Local checks

Run `node --test tests/cuts.test.js tests/sync.test.js tests/turns.test.js tests/review.test.js` with Node.js 18+ and `python -m unittest discover -s tests -v` in the ComfyUI Python environment with recent FFmpeg and FFprobe on PATH. Synthetic fixtures cover timing, masks, motion suggestions, cut and silence handling, speaker abstention, missing models, ranking, explicit selection, stream preservation, turn isolation and invalid inputs. Assess actual H3 results separately on a short tracked shot.

## Acknowledgements

The timing network adapts [SyncNet Python](https://github.com/joonson/syncnet_python) under its [MIT notice](LICENSE-SyncNet.md). J. S. Chung and A. Zisserman, *Out of time: automated lip sync in the wild*, ACCV Workshops, 2016.

Special thanks to [Alisson Anjos](https://github.com/alisson-anjos) for [Henge](https://github.com/alisson-anjos/Henge), whose friendly interface helped inspire this studio, and to [seitanism](https://github.com/seitanism) for [ComfyUI-H3-Motion-Context-MultiRef](https://github.com/seitanism/ComfyUI-H3-Motion-Context-MultiRef) and its H3 audio/video tools.

## License

The application source is available under the [MIT License](LICENSE), the same license used by Henge. ComfyUI, third-party nodes, Pika H3 Flex and all model weights have their own licenses and are not redistributed here.
