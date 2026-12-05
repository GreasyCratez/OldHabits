"""bent_spec.py - Old Habits' BENT page: what goes on the navy board (drawn by tools/bent_board.py).

The board is the pedal's memory: U1 (the play heads), the 3 minute memory bank U2-U5 (four 41256 DRAMs), the lap
counter U6 that counts SIZE, the clock crystal Y1 and the input buffer U7. The bends:
  ROT        a trimmer on the play heads' converter         -> the further back a head reads, the more it rots
  BIT STICK  a data line bridged on the first RAM            -> stuck / flipped bits written into the memory
  ADDR XOR   alligator leads across RAM address pins         -> the echo jumps around in power-of-two chunks
  GHOST      a hand-soldered wire from the input buffer      -> stray writes of the input into old memory spots
  SPLICE     a pot on the lap counter                        -> a bump and a level / tone step each SIZE lap
  LEAK       a leaky electrolytic on the clock               -> the echo slowly drifts in pitch
  RAM        which data lines are cut (16 / 12 / 8 bit words; 12 = the EHX 16-Second Delay's grit)
  BEND       the toggle that switches all of it in (down = the stock pedal)
"""

import bent_board as bb

PINK = (255, 112, 168)

U1 = (330, 286)            # play heads
BANK = [(590, 300), (690, 300), (790, 300), (890, 300)]   # U2..U5, the 3 minute memory
U6 = (130, 352)            # lap counter
Y1 = (130, 236)            # clock crystal
U7 = (1040, 226)           # input buffer


def parts(d, lyr):
    _ = lyr
    # U1: the play heads
    bb.dip(d, U1[0], U1[1], 28, 196, 58, ["OLD HABITS", "PLAY HEADS"], print_size=15)
    bb.silk_text(d, (U1[0] - 112, U1[1] + 54), "U1", 14)
    bb.trimpot(d, U1[0] - 60, 214, 26, 30)
    # the memory bank: four DRAMs in a silkscreen box
    bb.silk_rect(d, (BANK[0][0] - 52, 246, BANK[-1][0] + 52, 354), r=6)
    for k, (x, y) in enumerate(BANK):
        bb.dip(d, x, y, 16, 70, 40, ["41256", "-15"], socket=False, print_size=12)
        bb.silk_text(d, (x - 10, 336), "U%d" % (k + 2), 12)
    bb.silk_text(d, (BANK[0][0] - 48, 358), "3 MIN MEMORY  4 x 41256", 13)
    # Y1, U6 (lap counter) and the SPLICE pot
    bb.crystal(d, Y1[0], Y1[1], "12.288")
    bb.silk_text(d, (Y1[0] - 30, Y1[1] - 32), "Y1", 14)
    bb.ceramic(d, Y1[0] - 40, Y1[1] + 36, 9, "22p")
    bb.ceramic(d, Y1[0] + 40, Y1[1] + 36, 9, "22p")
    bb.dip(d, U6[0], U6[1], 16, 90, 34, ["4040", "LAP CNT"], print_size=11)
    bb.silk_text(d, (U6[0] - 46, U6[1] + 38), "U6", 12)
    # LEAK: a bulging electrolytic
    bb.electrolytic(d, 482, 404, 17, "", col=(30, 70, 40))
    bb.silk_text(d, (508, 380), "C12", 12)
    # U7: input buffer
    bb.dip(d, U7[0], U7[1], 8, 60, 34, ["TL072"], print_size=11)
    bb.silk_text(d, (U7[0] - 84, U7[1] - 8), "U7 IN", 12)
    bb.resistor(d, 940, 1000, 186)
    bb.film_box(d, 1100, 186, 40, 18, "1u")


def on_tape(d, lyr):
    _ = lyr
    # RAM: three spare chips taped above the switch, one per word size
    for k, (x, t) in enumerate(((728, "16"), (802, "12"), (876, "8"))):
        bb.dip(d, x, 455, 8, 40, 20, [t], socket=False, print_size=11)


PRODUCT = "Old Habits"
TABS = ["PEDAL", "HIDDEN", "DIPS", "MIDI", "BENT"]
ACTIVE = 4
DEMO = {"Rot": (0.4, "40 %"), "Bit Stick": (0.25, "25 %"), "Addr XOR": (0.0, "Off"), "Ghost": (0.55, "55 %"),
        "Splice": (0.3, "30 %"), "Leak": (0.45, "45 %"), "RAM": (1, ""), "Bend": (1, "")}

SPEC = dict(
    mask="navy",
    title="OLD HABITS",
    rev="REV GC-3",
    mascot=("elephant", 1022, 296, 0.8),
    seed=17,
    top=[
        dict(kind="knob", param="Rot", name="Rot", to=(U1[0] - 60, 200)),
        dict(kind="knob", param="Bit Stick", name="Bit Stick", to=(BANK[0][0], 262)),
        dict(kind="knob", param="Addr XOR", name="Addr XOR", to=(BANK[2][0], 262)),
        dict(kind="knob", param="Ghost", name="Ghost", to=(U7[0] + 20, 206)),
    ],
    bottom=[
        dict(kind="knob", param="Splice", name="Splice", to=(U6[0], 372)),
        dict(kind="knob", param="Leak", name="Leak", to=(482, 430)),
        dict(kind="seg", param="RAM", name="RAM", options=["16", "12", "8"]),
        dict(kind="toggle", param="Bend", name="BEND"),
    ],
    traces=[
        [(Y1[0] + 30, Y1[1]), (200, 236), (220, 256), (246, 256)],         # Y1 -> U1
        [(428, 280), (500, 280), (520, 300), (552, 300)],                    # U1 <-> bank
        [(428, 296), (492, 296), (508, 312), (552, 312)],
        [(428, 312), (484, 312), (500, 328), (552, 328)],
        [(U6[0] + 46, U6[1]), (210, 352), (232, 330), (246, 316)],         # lap counter -> U1
        [(1010, 226), (960, 226), (940, 246), (940, 280)],                  # input -> bank
    ],
    parts=parts,
    tape=[(802, 455, 230, 40, -1.2, 23)],
    on_tape=on_tape,
    wires=[
        ((U7[0] - 20, 244), (1000, 300), (940, 372), (BANK[3][0] + 20, 322), (90, 170, 240)),   # GHOST: input -> RAM
        ((BANK[0][0] - 20, 280), (BANK[0][0] - 6, 250), (BANK[0][0] + 18, 250), (BANK[0][0] + 26, 280), (240, 200, 40)),
    ],
    leads=[((BANK[2][0] - 20, 280), (BANK[3][0] + 20, 280), -70, -110, (220, 40, 40), 60)],
    glue=[(BANK[0][0] + 4, 246, 16, 10)],
    kapton=[(958, 338, 30, 14, 34, 21)],
    sticker=(1190, 206),
    notes=[
        (196, 160, "old tape rots", 19, -3),
        (520, 168, "stuck bits stay stuck", 18, 2),
        (850, 170, "jumpy", 19, -2),
        (1016, 270, "who wrote that?", 17, 3, PINK),
        (40, 446, "splice bump", 19, -4),
        (390, 404, "leaky", 20, 4),
        (1036, 410, "it never forgets", 18, -4, PINK),
        (1156, 450, "flip it", 20, -5),
    ],
    arrows=[],
    skulls=[(1150, 160, 10)],
    stars=[(40, 186), (1244, 446)],
    tag=(930, 420),
    legend=(566, 384),
)
