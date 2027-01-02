# LocalBench | Independent product and usability review

6 December 2026 · Local application · Windows / Edge, Playwright · 1366 × 768 and 390 × 740

**The first priority is keeping it visible which input each result belongs to.** A new dimer can sit on the left of the screen while the previous helix's result is still on the right. In a presentation a student could end up explaining the wrong example. A researcher could save an old output under the name of their new run. This risk should be addressed before any visual refresh.

![The dimer is selected, while the previous helix's 30-pair result and its export options are still on the right](ux/swap.png)

## Scope of the test

I ran the local server. In clean browser sessions I clicked the examples, used the file picker, made selections with the mouse, ran calculations, changed views and reloaded the page. The links below point to real screen recordings. The scores are expert judgement on task completion, comprehensibility, error prevention and context preservation. 5 means serious friction, 7 means the task can be completed without help, 9 means strong error prevention.

The three perspectives are based on the same review. No participant study, no independent numerical validation of the calculations, no test on a real phone, no concurrent load and no long-running memory measurement were carried out. Download contents, all formats, project restore, canvas link editing and the correctness of the dual-structure view are open test areas.

## What three people at the same desk are looking for

|Perspective|Score|Task and decision|
|---|---:|---|
|Biology student using it for the first time|7/10|Opening ubiquitin and getting to the numbers with Profile is easy. The next obstacle is how to read the net charge along with 7.01 and which colour is the calculated result. Keep the legend's fixed-colour warning.|
|Experienced researcher|6/10|The command palette, keyboard hints and export options are efficient. When the input changes, you have to consult the history to interpret the state of the previous job.|
|Final-year project jury|8/10|The live working examples, the version, the limitations and the synthetic-data labels are strong. The most revealing defence test is to change the input after a completed run and show which run the evidence belongs to.|

## Area scores

|Area|/10|Observation|
|---|---:|---|
|First impression and identity|7|[Home](ux/home.png) starts directly with data. The small brand mark and thin borders give the workspace little character.|
|Tool discovery|7|[Ctrl+K](ux/commands.png) gathers the file and project actions. The structure tools want a separate entry point.|
|File upload|8|The [preview](ux/pdb.png) states the source, type, chain and ambiguity clearly. Viewing and record selection are different targets.|
|Analysis flow|6|[Profile](ux/profile.png) is one click. In the RMSD form the run action is below the first screen.|
|Molecular Workbench|8|The [bench](ux/bench.png) keeps the document, the target and the inspector together. The first result is too narrow.|
|Research Canvas|6|[Pinning](ux/pinned.png) brings the document along with its version. Opening the canvas re-wraps the rows and hides the inspector.|
|Guided|7|The selection teaching works. The [structure form](ux/structure.png) loads technical detail in the first step.|
|Expert|7|[Shortcuts](ux/expert.png) and [advanced settings](ux/advanced.png) are reachable. It is hard to read how the active settings relate to the result.|
|Sequence interaction|8|[Selecting 1–16](ux/select.png) updated the target and the length. On a narrow screen the action names disappear.|
|3D protein|7|[Mol*](ux/model.png) loaded and [rotated with the mouse](ux/rotate.png). A single helix stayed small in a wide white area.|
|Native RMSD|6|The [initial and final value](ux/fit.png) come together with the unit and the pair count. An old result can be confused with a new input.|
|Superposition presentation|6|The transformation, atom pairs and rejection history are reachable. The overlay action is mixed in among the download buttons.|
|AMAS|8|The [alignment and score](ux/conservation.png) read off the same columns. The small click targets and the empty-column marker need attention.|
|Results and evidence|6|The job id and the check status are there. The readable name of the input is missing from the summary line.|
|Scientific explanations|7|Limits and assumptions are visible. Turkish explanations carry the same weight as English method text and internal file paths.|
|Navigation|6|Canvas behaves both as a top tab and as a panel toggle.|
|Hierarchy and density|6|The labels of the profile chart are very small while a wide empty area is left to the right of the card.|
|Performance|8|With a single 100 000-character record, opening and the command palette worked. A single run.|
|Narrow screen|4|At [390 px](ux/narrow.png) width the right-hand side of the Inspector text is cut off and the tool strip degrades to icons.|
|Overall usability|7|Getting to the first result is easy. Moving to a second input and result ownership are weaker.|

## Stress log

|Attempt|What I saw in the browser|
|---|---|
|[0 bytes](ux/empty.png) and [malformed FASTA](ux/invalid.png)|The empty file was reported. In a record titled bad with the content 123!?, the !? was flagged and the length showed as 2. In both cases 0 records were selected. How the numbers are handled is unclear.|
|[100,000 nt preview](ux/long.png) → [bench](ux/large.png) → Ctrl+K|The single record made of an ACGT repeat opened with the correct length. 832 ms passed between the open command and the screenshot being written. That includes a fixed 400 ms wait. This figure is not the application's pure render time.|
|Ubiquitin → drag → Esc → pin|1–16 and 16 aa appeared. After Esc the target became the whole sequence. The pinned card showed 76 aa and v1. When the canvas opened, 51 moved to the second row.|
|Profile → pin document → top Canvas button → reload|The [panel closed](ux/board.png) and the added notification stayed briefly. After the reload the document and the [profile result](ux/narrow.png) were there.|
|Synthetic PDB → preview → Mol* → drag|Viewing worked with 0 records selected. The helix rotated in an 896 × 594 render area. The source and confidence note stayed in place.|
|Helix → Run → dimer → Expert|30/30 pairs and 1.647294 Å appeared. Loading the dimer without re-running left the same value. In Expert mode the dimer inputs were preserved. This observation does not prove a calculation error.|
|RMSD waiting state|In an [early frame](ux/rmsd.png) the right-hand side was empty. On a repeat, after a 1.5 second wait the page was at the top and the result was visible. The persistent scroll bug did not reproduce.|
|AMAS → synthetic 5 × 16 → Run|15/16 columns were scored, the mean was 8.5333 and three identical columns were shown. The card said "reference engine only". The RMSD card said "independent check: agrees".|

## The 10 most important issues and their acceptance criteria

|Rank|Issue and impact|Recommendation and re-test|
|---|---|---|
|1 · Critical|[The old success state persists when the input changes](ux/swap.png). There is a risk of misattribution.|Pin the name of the example that was run to the result heading. When the input or a setting changes, show "Previous result · Helix". The distinction must be readable the moment the dimer is selected.|
|2 · High|The [narrow top bar](ux/narrow.png) makes access to the Inspector ambiguous.|Move secondary actions into a More menu. At 360 and 390 px widths every action must be reachable by touch.|
|3 · High|In the [long form](ux/rmsd.png) starting and the result are on different screens.|Pin Run and the job status below the form. At 768 px height, starting and completion must be followable without scrolling.|
|4 · High|[Canvas](ux/pinned.png) and Bench look active at the same time. Clicking again closes the panel.|Use "Show/hide canvas" with a pressed state. When it closes, the success message must not promise an open panel.|
|5 · High|The [evidence states](ux/conservation.png) compress different confidence scopes.|Add the method, the scope and the name of the input that was run to the "What was checked in this run?" expansion. A student should be able to explain both labels.|
|6 · Medium|The [chart](ux/profile.png) is squeezed into a narrow card.|Let a single result span two columns. Every category should be readable with its name and value on keyboard focus.|
|7 · Medium|[Overlay](ux/fit.png) is lost in the export group.|Put "Compare in 3D" next to the RMSD value. Keep the file formats in the download row.|
|8 · Medium|The [Guided form](ux/structure.png) starts with technical field names.|Show "Compare two structures" and the required inputs first. Move the engine version and parameter keys into the method detail.|
|9 · Medium|In the [preview](ux/pdb.png) there are two separate ways to open next to a zero selection.|Separate "Open in 3D" from "Load selected chains into the bench". The second action should explain its selection requirement itself.|
|10 · Medium|[When the canvas opens](ux/pinned.png) the sequence reflows. The visual position can be lost.|Keep the first residue of the selection visible. In a long document the same position must stay on screen when the panel opens and closes.|

## Design direction — one document, linked views

![Using the bench together with the canvas](ux/pinned.png)

Let LocalBench's distinguishing move be that the user can go from a single letter to the evidence about that letter. I propose a persistent sequence ruler in the centre, aligned analysis tracks underneath, and an inspector on the right that changes with the selection. Let the top row carry the document, version, selection and last run status. Let the canvas and the 3D view dock into the same area. Keep the examples and the open background on Home. Reserve the dark petrol colour for active tools and a separate accent colour for the selection. Let the legend define what the scientific colours mean.

For instance, when a student hovers over a column in the AMAS chart, let a thin vertical cursor pass through all rows. Let a click lock the position. Let the inspector open the explanation for that column. Let the researcher copy the number and the source id in the same view. Let the 3D mapping highlight only when there is a verified positional correspondence. Let positions without a match be marked explicitly.

**Motion design.** Let the selection follow the drag without lag. On pinning, let a small copy of the card move into its place on the canvas within 180 ms. While the panel opens, let the selected position stay fixed for 160 ms. Animating an old value through intermediate numbers when the result changes makes scientific reading harder. Let the new value settle in a single frame and its source be highlighted for 200 ms. With reduced-motion preference, use a direct state change.

## The order for tonight

Approximate times for a single developer. The first three items plus the repeat test make up roughly a 3–4 hour scope.

1. **60–90 min** — Add the example name and the previous-run label to the result. Repeat the helix → dimer and setting-change scenarios.
2. **35–50 min** — Narrow the top bar and clarify the open/closed state of the Canvas button. Check at 390 and 1366 px.
3. **45–60 min** — Bring the 3D comparison forward, widen the single profile card, and explain the scope of the evidence labels in short sentences.
4. **30–40 min** — In a clean session, re-test a malformed file, a large record, selection, mode switching and two synthetic analyses. Compare the result heading with the exported job id.

**Next iteration, 1–3 days.** Fixed run checks, portable keyboard focus, a column inspector and panel behaviour that preserves the selection position. Ask the student which input was calculated, the researcher how to find the previous job, and the jury which check actually ran. Record the first response and the mis-clicks.

**Large redesign, a few weeks of prototyping and validation.** Dockable areas, versioned result history, sequence–alignment–3D position mapping and a source-linked canvas. First test the move from selection to evidence on a single example. The success criterion is that a participant can find the same position and the source run again without help.
