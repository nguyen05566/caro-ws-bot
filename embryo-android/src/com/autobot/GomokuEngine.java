package com.autobot;

/**
 * Drop-in replacement for the original Java GomokuEngine (same public API).
 * Move computation is delegated to the Embryo Caro6 engine running under
 * qemu-x86_64 (see EmbryoBridge). Any failure falls back to the original
 * Java engine (GomokuEngineJava) so the bot keeps playing.
 * Board encoding (unchanged): byte 0 = empty, 1 = bot stones, 2 = opponent.
 */
public class GomokuEngine {
    private final int W;
    private final int H;
    private final byte[] board;
    private final GomokuEngineJava fallback;

    public GomokuEngine(int w, int h) {
        this.W = w;
        this.H = h;
        this.board = new byte[w * h];
        this.fallback = new GomokuEngineJava(w, h);
    }

    public void init() {
        try {
            fallback.setBoard(board);
            fallback.init();
        } catch (Throwable t) {
        }
    }

    public void setBoard(byte[] b) {
        int n = Math.min(this.board.length, b.length);
        System.arraycopy(b, 0, this.board, 0, n);
    }

    public boolean winAt(int x, int y) {
        try {
            fallback.setBoard(board);
            return fallback.winAt(x, y);
        } catch (Throwable t) {
            return false;
        }
    }

    public int best(int side, int depth, int nodes, long timeMs) {
        int budget = (int) Math.min(Math.max(timeMs, 200L), 15000L);
        try {
            int pos = EmbryoBridge.computeMove(board, W, H, budget);
            if (pos >= 0 && pos < board.length && board[pos] == 0) {
                AutoPlay.log("embryo best pos=" + pos + " (fallback=false)");
                return pos;
            }
            AutoPlay.log("embryo best failed pos=" + pos + ", using Java fallback");
        } catch (Throwable t) {
            AutoPlay.log("embryo best err: " + t + ", using Java fallback");
        }
        try {
            fallback.setBoard(board);
            fallback.init();
            return fallback.best(side, depth, nodes, timeMs);
        } catch (Throwable t) {
            AutoPlay.log("fallback err: " + t);
            return -1;
        }
    }
}
