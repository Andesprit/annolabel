# Design

**The idea: a plate.** Old natural-history books show one picture with numbered figures and a key below. AnnoLabel does the same everywhere: on review pictures, plates, contact sheets and the page.

- **A number is an object.** It follows the saved order and is the same in `check`, `page` and `plate`.
- **A color is a label.** Never use color alone; the number and the name are always there too.
- **An outline is two lines:** a light color inside a near-black edge. On every background one of them has at least 3:1 contrast. A test checks all 256 grays.
- **Colors** start from the Okabe and Ito set and are tuned to stay apart for people with red or green color blindness. They live in `modules/plate.py`; the page gets them from there.
- **Type** is Sofia Sans: a narrow bold cut for numbers, regular for names, extra bold for one title. Names it cannot write use a system font.
- **The photo gets the room.** White paper, thin rules, no shadows, no cards. Orange-brown text means "look again" and nothing else.
- **One question at a time.** "Is this right?" shows one object large, with one reason. The number of labels left to look at is always there, and so is the end.
- **Motion** is used once: after "Resize all", the outlines travel to their place, so you see what changed. It is off when the system asks for less motion.
- **Words** are short and plain. A button says what happens: "Remove 9", "Save fixes in 2 pictures".
