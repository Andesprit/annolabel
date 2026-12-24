# Product

**For whom.** People who let a vision agent label pictures, and have to trust the result.

**The promise.** The agent does the drawing. You see at once which labels are wrong, and fix them in seconds.

**The path.** `task` gives the agent exact pixels. `submit` saves. `check` finds the doubtful labels. `page` lets a person fix them. `export` writes the dataset.

**Rules**

1. Runs on your computer. No model calls, no server, no account. Say clearly that the agent itself sends photos to its provider.
2. Every answer names the next command. An agent needs no other instructions.
3. An error says what is wrong and how to go on. A failed command changes nothing.
4. A finding is a reason to look, never a proof. False alarms cost trust, so weak evidence stays silent.
5. Saved labels stay readable in every later version.
6. What a person checked is never changed by an agent, and never lost.
7. Say how sure we are with a number that was tested against known mistakes.

**Not here.** Models, video, keypoints, polygons with holes, user accounts.
