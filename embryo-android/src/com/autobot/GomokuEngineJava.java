package com.autobot;

import java.util.Arrays;

/* loaded from: /tmp/classes4.dex */
public class GomokuEngineJava {
    private static final int[] DX = {1, 0, 1, 1};
    private static final int[] DY = {0, 1, 1, -1};
    private static final int KROOT = 16;
    private static final int KSEARCH = 12;
    private static final int MAXNEAR = 24;
    private static final int MAXPLY = 16;
    private static final int W1_HALF = 10;
    private static final int W1_OPEN = 20;
    private static final int W2_HALF = 120;
    private static final int W2_OPEN = 250;
    private static final int W3_HALF = 900;
    private static final int W3_OPEN = 12000;
    private static final int W4_HALF = 15000;
    private static final int W4_OPEN = 300000;
    private static final int W5 = 1000000;
    private static final int WINSCORE = 10000000;
    private final int H;
    private final int MW;
    private final int N;
    private final int W;
    private final byte[] board;
    private final int[] cellw;
    private final byte[] cellwn;
    private final int[] cnt;
    private final int[] endw;
    private final byte[] endwn;
    private final int[] gaPool;
    private final int[] mvPool;
    private final int[] nearc;
    private final int[] wcells;
    private final int[] wnext;
    private final int[] wprev;
    private final int[] score = new int[2];
    private int nwin = 0;
    private int nodesLeft = 0;
    private boolean aborted = false;
    private long deadline = 0;
    private boolean built = false;

    public GomokuEngineJava(int i, int i2) {
        this.W = i;
        this.H = i2;
        this.N = i * i2;
        int i3 = i >= 5 ? ((i - 4) * i2) + 0 : 0;
        if (i2 >= 5) {
            int i4 = i2 - 4;
            i3 += (i4 * i) + (i4 * 2 * Math.max(0, i - 4));
        }
        this.MW = i3 + 16;
        this.board = new byte[this.N];
        this.nearc = new int[this.N];
        this.cnt = new int[this.MW * 2];
        this.wprev = new int[this.MW];
        this.wnext = new int[this.MW];
        this.wcells = new int[this.MW * 5];
        this.cellw = new int[this.N * MAXNEAR];
        this.cellwn = new byte[this.N];
        this.endw = new int[this.N * 8];
        this.endwn = new byte[this.N];
        this.mvPool = new int[256];
        this.gaPool = new int[256];
    }

    private void addwin(int i, int i2, int i3, int i4) {
        int i5 = this.nwin;
        this.nwin = i5 + 1;
        for (int i6 = 0; i6 < 5; i6++) {
            int i7 = (((i6 * i4) + i2) * this.W) + (i6 * i3) + i;
            this.wcells[(i5 * 5) + i6] = i7;
            int[] iArr = this.cellw;
            int i8 = i7 * MAXNEAR;
            byte[] bArr = this.cellwn;
            byte b = bArr[i7];
            bArr[i7] = (byte) (b + 1);
            iArr[i8 + b] = i5;
        }
        int i9 = i - i3;
        int i10 = i2 - i4;
        int i11 = i + (i3 * 5);
        int i12 = i2 + (i4 * 5);
        int i13 = -1;
        this.wprev[i5] = (i9 < 0 || i9 >= this.W || i10 < 0 || i10 >= this.H) ? -1 : (i10 * this.W) + i9;
        int[] iArr2 = this.wnext;
        if (i11 >= 0 && i11 < this.W && i12 >= 0 && i12 < this.H) {
            i13 = (i12 * this.W) + i11;
        }
        iArr2[i5] = i13;
        if (this.wprev[i5] >= 0 && this.endwn[this.wprev[i5]] < 8) {
            int[] iArr3 = this.endw;
            int i14 = this.wprev[i5] * 8;
            byte[] bArr2 = this.endwn;
            int i15 = this.wprev[i5];
            byte b2 = bArr2[i15];
            bArr2[i15] = (byte) (b2 + 1);
            iArr3[i14 + b2] = i5;
        }
        if (this.wnext[i5] >= 0 && this.endwn[this.wnext[i5]] < 8) {
            int[] iArr4 = this.endw;
            int i16 = this.wnext[i5] * 8;
            byte[] bArr3 = this.endwn;
            int i17 = this.wnext[i5];
            byte b3 = bArr3[i17];
            bArr3[i17] = (byte) (b3 + 1);
            iArr4[i16 + b3] = i5;
        }
    }

    private void buildWindows() {
        for (int i = 0; i < this.H; i++) {
            for (int i2 = 0; i2 + 4 < this.W; i2++) {
                addwin(i2, i, 1, 0);
            }
        }
        for (int i3 = 0; i3 < this.W; i3++) {
            for (int i4 = 0; i4 + 4 < this.H; i4++) {
                addwin(i3, i4, 0, 1);
            }
        }
        for (int i5 = 0; i5 + 4 < this.H; i5++) {
            for (int i6 = 0; i6 + 4 < this.W; i6++) {
                addwin(i6, i5, 1, 1);
            }
        }
        for (int i7 = 0; i7 + 4 < this.H; i7++) {
            for (int i8 = 4; i8 < this.W; i8++) {
                addwin(i8, i7, -1, 1);
            }
        }
        this.built = true;
    }

    private void bumpNear(int i, int i2) {
        int i3 = i % this.W;
        int i4 = i / this.W;
        for (int i5 = -2; i5 <= 2; i5++) {
            for (int i6 = -2; i6 <= 2; i6++) {
                if (i6 != 0 || i5 != 0) {
                    int i7 = i3 + i6;
                    int i8 = i4 + i5;
                    if (i7 >= 0 && i7 < this.W && i8 >= 0 && i8 < this.H) {
                        int[] iArr = this.nearc;
                        int i9 = (i8 * this.W) + i7;
                        iArr[i9] = iArr[i9] + i2;
                    }
                }
            }
        }
    }

    private int wvalN(int i, int i2, int i3) {
        int i4;
        if (this.cnt[((1 - i2) * this.MW) + i] != 0) {
            return 0;
        }
        int i5 = this.wprev[i];
        int i6 = this.wnext[i];
        byte b = i5 >= 0 ? this.board[i5] : (byte) 0;
        byte b2 = i6 >= 0 ? this.board[i6] : (byte) 0;
        int i7 = (i5 < 0 || b != 0) ? 0 : 1;
        int i8 = (i6 < 0 || b2 != 0) ? 0 : 1;
        if (i3 == 5) {
            if ((i5 >= 0 && b == i2 + 1) || (i6 >= 0 && b2 == i2 + 1)) {
                return 0;
            }
            if (i7 == 0 && i8 == 0) {
                return 0;
            }
            return W5;
        }
        if (i5 >= 0 && b == (i4 = i2 + 1) && i6 >= 0 && b2 == i4) {
            return 0;
        }
        int i9 = i7 + i8;
        switch (i3) {
            case 1:
                if (i9 < 2) {
                    if (i9 == 1) {
                    }
                }
                break;
            case 2:
                if (i9 < 2) {
                    if (i9 == 1) {
                    }
                }
                break;
            case 3:
                if (i9 < 2) {
                    if (i9 == 1) {
                    }
                }
                break;
            case 4:
                if (i9 < 2) {
                    if (i9 == 1) {
                    }
                }
                break;
        }
        return 0;
    }

    private int wval(int i, int i2) {
        return wvalN(i, i2, this.cnt[(this.MW * i2) + i]);
    }

    private int gainBoth(int i, int i2, int i3) {
        byte b = this.cellwn[i];
        int i4 = i * MAXNEAR;
        int i5 = 0;
        int i6 = 0;
        for (int i7 = 0; i7 < b; i7++) {
            int i8 = this.cellw[i4 + i7];
            if (this.cnt[(this.MW * i3) + i8] == 0) {
                int i9 = this.cnt[(this.MW * i2) + i8];
                i5 += wvalN(i8, i2, i9 + 1) - wvalN(i8, i2, i9);
            }
            if (this.cnt[(this.MW * i2) + i8] == 0) {
                int i10 = this.cnt[(this.MW * i3) + i8];
                i6 += wvalN(i8, i3, i10 + 1) - wvalN(i8, i3, i10);
            }
        }
        return i5 + ((i6 * 9) / W1_HALF);
    }

    private void place(int i, int i2) {
        int i3 = i2 - 1;
        byte b = this.endwn[i];
        int i4 = i * 8;
        byte b2 = this.cellwn[i];
        int i5 = i * MAXNEAR;
        for (int i6 = 0; i6 < b; i6++) {
            int i7 = this.endw[i4 + i6];
            int[] iArr = this.score;
            iArr[0] = iArr[0] - wval(i7, 0);
            int[] iArr2 = this.score;
            iArr2[1] = iArr2[1] - wval(i7, 1);
        }
        for (int i8 = 0; i8 < b2; i8++) {
            int i9 = this.cellw[i5 + i8];
            int[] iArr3 = this.score;
            iArr3[0] = iArr3[0] - wval(i9, 0);
            int[] iArr4 = this.score;
            iArr4[1] = iArr4[1] - wval(i9, 1);
        }
        this.board[i] = (byte) i2;
        for (int i10 = 0; i10 < b2; i10++) {
            int[] iArr5 = this.cnt;
            int i11 = (this.MW * i3) + this.cellw[i5 + i10];
            iArr5[i11] = iArr5[i11] + 1;
        }
        bumpNear(i, 1);
        for (int i12 = 0; i12 < b2; i12++) {
            int i13 = this.cellw[i5 + i12];
            int[] iArr6 = this.score;
            iArr6[0] = iArr6[0] + wval(i13, 0);
            int[] iArr7 = this.score;
            iArr7[1] = iArr7[1] + wval(i13, 1);
        }
        for (int i14 = 0; i14 < b; i14++) {
            int i15 = this.endw[i4 + i14];
            int[] iArr8 = this.score;
            iArr8[0] = iArr8[0] + wval(i15, 0);
            int[] iArr9 = this.score;
            iArr9[1] = iArr9[1] + wval(i15, 1);
        }
    }

    private void unplace(int i, int i2) {
        int i3 = i2 - 1;
        byte b = this.endwn[i];
        int i4 = i * 8;
        byte b2 = this.cellwn[i];
        int i5 = i * MAXNEAR;
        for (int i6 = 0; i6 < b; i6++) {
            int i7 = this.endw[i4 + i6];
            int[] iArr = this.score;
            iArr[0] = iArr[0] - wval(i7, 0);
            int[] iArr2 = this.score;
            iArr2[1] = iArr2[1] - wval(i7, 1);
        }
        for (int i8 = 0; i8 < b2; i8++) {
            int i9 = this.cellw[i5 + i8];
            int[] iArr3 = this.score;
            iArr3[0] = iArr3[0] - wval(i9, 0);
            int[] iArr4 = this.score;
            iArr4[1] = iArr4[1] - wval(i9, 1);
        }
        for (int i10 = 0; i10 < b2; i10++) {
            int[] iArr5 = this.cnt;
            int i11 = (this.MW * i3) + this.cellw[i5 + i10];
            iArr5[i11] = iArr5[i11] - 1;
        }
        this.board[i] = 0;
        bumpNear(i, -1);
        for (int i12 = 0; i12 < b2; i12++) {
            int i13 = this.cellw[i5 + i12];
            int[] iArr6 = this.score;
            iArr6[0] = iArr6[0] + wval(i13, 0);
            int[] iArr7 = this.score;
            iArr7[1] = iArr7[1] + wval(i13, 1);
        }
        for (int i14 = 0; i14 < b; i14++) {
            int i15 = this.endw[i4 + i14];
            int[] iArr8 = this.score;
            iArr8[0] = iArr8[0] + wval(i15, 0);
            int[] iArr9 = this.score;
            iArr9[1] = iArr9[1] + wval(i15, 1);
        }
    }

    public boolean winAt(int i, int i2) {
        int i3 = i % this.W;
        int i4 = i / this.W;
        for (int i5 = 0; i5 < 4; i5++) {
            int i6 = i4;
            int i7 = i3;
            while (i7 - DX[i5] >= 0 && i7 - DX[i5] < this.W && i6 - DY[i5] >= 0 && i6 - DY[i5] < this.H && this.board[((i6 - DY[i5]) * this.W) + (i7 - DX[i5])] == i2) {
                i7 -= DX[i5];
                i6 -= DY[i5];
            }
            int i8 = i4;
            int i9 = i3;
            while (DX[i5] + i9 >= 0 && DX[i5] + i9 < this.W && DY[i5] + i8 >= 0 && DY[i5] + i8 < this.H && this.board[((DY[i5] + i8) * this.W) + DX[i5] + i9] == i2) {
                i9 += DX[i5];
                i8 += DY[i5];
            }
            int i10 = i7;
            int i11 = i6;
            int i12 = 0;
            while (true) {
                i12++;
                if (i10 == i9 && i11 == i8) {
                    break;
                }
                i10 += DX[i5];
                i11 += DY[i5];
            }
            if (i12 == 5) {
                int i13 = i7 - DX[i5];
                int i14 = i6 - DY[i5];
                int i15 = i9 + DX[i5];
                int i16 = i8 + DY[i5];
                boolean z = i13 >= 0 && i13 < this.W && i14 >= 0 && i14 < this.H && this.board[(i14 * this.W) + i13] != 0;
                boolean z2 = i15 >= 0 && i15 < this.W && i16 >= 0 && i16 < this.H && this.board[(i16 * this.W) + i15] != 0;
                if (!z || !z2) {
                    return true;
                }
            }
        }
        return false;
    }

    private int evaluate(int i) {
        int i2 = i - 1;
        return this.score[i2] - ((this.score[1 - i2] * 13) / W1_HALF);
    }

    private int genmoves(int i, int i2, int i3) {
        int i4 = i2 * 16;
        int i5 = i - 1;
        int i6 = 1 - i5;
        int i7 = 0;
        for (int i8 = 0; i8 < this.N; i8++) {
            if (this.nearc[i8] != 0 && this.board[i8] == 0) {
                int gainBoth = gainBoth(i8, i5, i6);
                int i9 = i7 < i3 ? i7 : i3 - 1;
                while (i9 > 0) {
                    int i10 = i4 + i9;
                    int i11 = i10 - 1;
                    if (gainBoth <= this.gaPool[i11]) {
                        break;
                    }
                    this.gaPool[i10] = this.gaPool[i11];
                    this.mvPool[i10] = this.mvPool[i11];
                    i9--;
                }
                int i12 = i9 + i4;
                this.gaPool[i12] = gainBoth;
                this.mvPool[i12] = i8;
                if (i7 < i3) {
                    i7++;
                }
            }
        }
        return i7;
    }

    private int search(int i, int i2, int i3, int i4, int i5) {
        int i6;
        int i7;
        int i8 = this.nodesLeft - 1;
        this.nodesLeft = i8;
        if (i8 <= 0) {
            this.aborted = true;
            return 0;
        }
        if ((this.nodesLeft & 63) == 0 && System.currentTimeMillis() >= this.deadline) {
            this.aborted = true;
            return 0;
        }
        if (i <= 0) {
            return evaluate(i4);
        }
        int i9 = i5 * 16;
        int genmoves = genmoves(i4, i5, KSEARCH);
        if (genmoves == 0) {
            return evaluate(i4);
        }
        int i10 = i2;
        int i11 = -10000000;
        for (int i12 = 0; i12 < genmoves; i12++) {
            int i13 = this.mvPool[i9 + i12];
            place(i13, i4);
            if (winAt(i13, i4)) {
                i7 = WINSCORE - i5;
                i6 = i13;
            } else {
                i6 = i13;
                i7 = -search(i - 1, -i3, -i10, 3 - i4, i5 + 1);
            }
            unplace(i6, i4);
            if (this.aborted) {
                return 0;
            }
            if (i7 > i11) {
                i11 = i7;
            }
            if (i11 > i10) {
                i10 = i11;
            }
            if (i10 >= i3) {
                break;
            }
        }
        return i11;
    }

    /* JADX WARN: Multi-variable type inference failed */
    /* JADX WARN: Type inference failed for: r7v0 */
    /* JADX WARN: Type inference failed for: r7v1, types: [boolean, int] */
    /* JADX WARN: Type inference failed for: r7v4 */
    public int best(int i, int i2, int i3, long j) {
        int i4;
        int i5;
        int i6;
        int i7;
        if (!nearcSome()) {
            return ((this.H / 2) * this.W) + (this.W / 2);
        }
        ?? r7 = 0;
        int i8 = 0;
        while (true) {
            int i9 = 16;
            if (i8 >= 2) {
                this.deadline = System.currentTimeMillis() + j;
                int i10 = 2;
                int i11 = -1;
                int i12 = -20000000;
                while (i10 <= i2) {
                    this.nodesLeft = i3;
                    this.aborted = r7;
                    int genmoves = genmoves(i, r7, i9);
                    if (genmoves == 0) {
                        break;
                    }
                    if (i11 >= 0) {
                        int i13 = 0;
                        while (true) {
                            if (i13 >= genmoves) {
                                break;
                            }
                            if (this.mvPool[i13] == i11) {
                                int i14 = this.mvPool[i13];
                                int i15 = this.gaPool[i13];
                                while (i13 > 0) {
                                    int i16 = i13 - 1;
                                    this.mvPool[i13] = this.mvPool[i16];
                                    this.gaPool[i13] = this.gaPool[i16];
                                    i13--;
                                }
                                this.mvPool[0] = i14;
                                this.gaPool[0] = i15;
                            } else {
                                i13++;
                            }
                        }
                    }
                    int i17 = -20000000;
                    int i18 = -20000000;
                    int i19 = 0;
                    int i20 = -1;
                    while (true) {
                        if (i19 >= genmoves) {
                            i4 = i18;
                            break;
                        }
                        int i21 = this.mvPool[i19];
                        place(i21, i);
                        if (winAt(i21, i)) {
                            i5 = genmoves;
                            i7 = i17;
                            i4 = i18;
                            i6 = i21;
                            i17 = 9999999;
                        } else {
                            i5 = genmoves;
                            i4 = i18;
                            i6 = i21;
                            i7 = i17;
                            i17 = -search(i10 - 1, -20000000, -i17, 3 - i, 1);
                        }
                        unplace(i6, i);
                        if (this.aborted) {
                            break;
                        }
                        if (i17 > i4) {
                            i18 = i17;
                            i20 = i6;
                        } else {
                            i18 = i4;
                        }
                        if (i17 <= i7) {
                            i17 = i7;
                        }
                        i19++;
                        genmoves = i5;
                    }
                    if (!this.aborted && i20 >= 0) {
                        i12 = i4;
                        i11 = i20;
                    }
                    if (i12 >= 9999980 || this.nodesLeft <= 0 || this.aborted) {
                        break;
                    }
                    i10 += 2;
                    r7 = 0;
                    i9 = 16;
                }
                return i11;
            }
            int i22 = i8 == 0 ? i : 3 - i;
            int genmoves2 = genmoves(i22, 0, 16);
            for (int i23 = 0; i23 < genmoves2; i23++) {
                int i24 = this.mvPool[i23];
                place(i24, i22);
                boolean winAt = winAt(i24, i22);
                unplace(i24, i22);
                if (winAt) {
                    return i24;
                }
            }
            i8++;
        }
    }

    private boolean nearcSome() {
        for (int i = 0; i < this.N; i++) {
            if (this.board[i] != 0) {
                return true;
            }
        }
        return false;
    }

    public void init() {
        if (!this.built) {
            buildWindows();
        }
        Arrays.fill(this.cnt, 0);
        Arrays.fill(this.nearc, 0);
        int[] iArr = this.score;
        this.score[1] = 0;
        iArr[0] = 0;
        for (int i = 0; i < this.N; i++) {
            if (this.board[i] != 0) {
                int i2 = this.board[i] - 1;
                byte b = this.cellwn[i];
                int i3 = i * MAXNEAR;
                for (int i4 = 0; i4 < b; i4++) {
                    int[] iArr2 = this.cnt;
                    int i5 = (this.MW * i2) + this.cellw[i3 + i4];
                    iArr2[i5] = iArr2[i5] + 1;
                }
                bumpNear(i, 1);
            }
        }
        for (int i6 = 0; i6 < this.nwin; i6++) {
            int[] iArr3 = this.score;
            iArr3[0] = iArr3[0] + wval(i6, 0);
            int[] iArr4 = this.score;
            iArr4[1] = iArr4[1] + wval(i6, 1);
        }
    }

    public void setBoard(byte[] bArr) {
        System.arraycopy(bArr, 0, this.board, 0, Math.min(this.N, bArr.length));
    }
}
