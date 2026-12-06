package com.autobot;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class EmbryoBridge {
    private static Process proc;
    private static BufferedWriter procIn;
    private static BlockingQueue<String> lines;
    private static Thread readerThread;
    private static int curW = -1;
    private static int curH = -1;
    private static boolean extracted = false;
    private static final Pattern MOVE_RE = Pattern.compile("^\\s*(\\d+)\\s*,\\s*(\\d+)\\s*$");
    private static final String[] LIBS = {
        "ld-linux-x86-64.so.2", "libc.so.6", "libm.so.6", "libmvec.so.1", "libstdc++.so.6", "libgcc_s.so.1"
    };

    private static File appFilesDir() {
        try {
            Field appField = Class.forName("com.badlogic.gdx.Gdx").getField("app");
            Object app = appField.get(null);
            Method mCtx = app.getClass().getMethod("getApplicationContext");
            Object ctx = mCtx.invoke(app);
            Method mFiles = ctx.getClass().getMethod("getFilesDir");
            return (File) mFiles.invoke(ctx);
        } catch (Throwable t) {
            return null;
        }
    }

    private static boolean copyAsset(Object assets, String assetPath, File dest) {
        InputStream in = null;
        FileOutputStream out = null;
        try {
            Method mOpen = assets.getClass().getMethod("open", String.class);
            in = (InputStream) mOpen.invoke(assets, assetPath);
            dest.getParentFile().mkdirs();
            out = new FileOutputStream(dest);
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
            }
            out.flush();
            return true;
        } catch (Throwable t) {
            return false;
        } finally {
            try { if (in != null) in.close(); } catch (Throwable t) {}
            try { if (out != null) out.close(); } catch (Throwable t) {}
        }
    }

    private static Object appAssets() {
        try {
            Field appField = Class.forName("com.badlogic.gdx.Gdx").getField("app");
            Object app = appField.get(null);
            Method mCtx = app.getClass().getMethod("getApplicationContext");
            Object ctx = mCtx.invoke(app);
            Method mAssets = ctx.getClass().getMethod("getAssets");
            return mAssets.invoke(ctx);
        } catch (Throwable t) {
            return null;
        }
    }

    private static synchronized boolean ensureExtracted() {
        if (extracted) return true;
        File base = appFilesDir();
        if (base == null) return false;
        File dir = new File(base, "embryo");
        File qemu = new File(dir, "qemu-x86_64");
        File embryo = new File(dir, "pbrain-embryo.x86_64");
        File sysroot = new File(dir, "sysroot");
        if (qemu.exists() && embryo.exists() && new File(sysroot, "lib64/ld-linux-x86-64.so.2").exists()) {
            extracted = true;
            return true;
        }
        Object assets = appAssets();
        if (assets == null) return false;
        boolean ok = true;
        ok = copyAsset(assets, "embryo/qemu-x86_64", qemu) && ok;
        ok = copyAsset(assets, "embryo/pbrain-embryo.x86_64", embryo) && ok;
        for (int i = 0; i < LIBS.length; i++) {
            String lib = LIBS[i];
            File d1 = new File(sysroot, "lib/x86_64-linux-gnu/" + lib);
            File d2 = new File(sysroot, "usr/lib/x86_64-linux-gnu/" + lib);
            if (lib.equals("ld-linux-x86-64.so.2")) {
                ok = copyAsset(assets, "embryo/sysroot/lib64/" + lib, new File(sysroot, "lib64/" + lib)) && ok;
            } else {
                ok = copyAsset(assets, "embryo/sysroot/lib/x86_64-linux-gnu/" + lib, d1) && ok;
                ok = copyAsset(assets, "embryo/sysroot/usr/lib/x86_64-linux-gnu/" + lib, d2) && ok;
            }
        }
        try { qemu.setExecutable(true, true); } catch (Throwable t) {}
        try { embryo.setExecutable(true, true); } catch (Throwable t) {}
        extracted = ok;
        AutoPlay.log("embryo extracted ok=" + ok + " dir=" + dir.getAbsolutePath());
        return ok;
    }

    private static synchronized void killProc() {
        try { if (procIn != null) { procIn.write("END\n"); procIn.flush(); } } catch (Throwable t) {}
        try { if (proc != null) proc.destroy(); } catch (Throwable t) {}
        proc = null; procIn = null; lines = null; readerThread = null;
        curW = -1; curH = -1;
    }

    private static void send(String s) throws Exception {
        procIn.write(s);
        procIn.write(10);
        procIn.flush();
        AutoPlay.log("[embryo>] " + s);
    }

    private static String pollLine(long timeoutMs) {
        try {
            String s = lines.poll(timeoutMs, TimeUnit.MILLISECONDS);
            if (s != null) AutoPlay.log("[embryo<] " + s);
            return s;
        } catch (InterruptedException e) {
            return null;
        }
    }

    private static boolean readOk(long timeoutMs) {
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (System.currentTimeMillis() < deadline) {
            String s = pollLine(200);
            if (s == null) continue;
            if (s.trim().equalsIgnoreCase("OK")) return true;
        }
        return false;
    }

    private static synchronized boolean ensureProcess(int w, int h, int timeMs) {
        if (proc != null) {
            try {
                if (proc.isAlive() && curW == w && curH == h) return true;
            } catch (Throwable t) {}
            killProc();
        }
        if (!ensureExtracted()) return false;
        File base = appFilesDir();
        if (base == null) return false;
        File dir = new File(base, "embryo");
        File qemu = new File(dir, "qemu-x86_64");
        File embryo = new File(dir, "pbrain-embryo.x86_64");
        File sysroot = new File(dir, "sysroot");
        try {
            ProcessBuilder pb = new ProcessBuilder(
                qemu.getAbsolutePath(), "-L", sysroot.getAbsolutePath(), embryo.getAbsolutePath());
            pb.directory(dir);
            pb.redirectError(new File("/dev/null"));
            proc = pb.start();
            procIn = new BufferedWriter(new OutputStreamWriter(proc.getOutputStream(), "UTF-8"));
            final BufferedReader rdr = new BufferedReader(new InputStreamReader(proc.getInputStream(), "UTF-8"));
            lines = new LinkedBlockingQueue<String>();
            readerThread = new Thread(new Runnable() {
                public void run() {
                    try {
                        String line;
                        while ((line = rdr.readLine()) != null) {
                            lines.offer(line.trim());
                        }
                    } catch (Throwable t) {}
                }
            }, "embryo-reader");
            readerThread.setDaemon(true);
            readerThread.start();
            send("RECTSTART " + w + "," + h);
            if (!readOk(8000)) { killProc(); return false; }
            send("INFO timeout_turn " + timeMs);
            send("INFO timeout_match 1800000");
            send("INFO time_left 1800000");
            send("INFO ponder 1");
            Thread.sleep(150);
            String s;
            while ((s = pollLine(60)) != null) { /* drain */ }
            curW = w; curH = h;
            AutoPlay.log("embryo process started " + w + "x" + h);
            return true;
        } catch (Throwable t) {
            AutoPlay.log("embryo spawn err: " + t);
            killProc();
            return false;
        }
    }

    public static synchronized int computeMove(byte[] board, int w, int h, int timeMs) {
        try {
            if (!ensureProcess(w, h, timeMs)) return -1;
            send("INFO timeout_turn " + timeMs);
            send("INFO timeout_match 1800000");
            send("INFO time_left 1800000");
            send("BOARD");
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    byte v = board[y * w + x];
                    if (v != 0) {
                        send(x + "," + y + "," + (v == 1 ? 1 : 2));
                    }
                }
            }
            send("DONE");
            long deadline = System.currentTimeMillis() + timeMs + 2500L;
            while (System.currentTimeMillis() < deadline) {
                String s = pollLine(200);
                if (s == null) continue;
                if (s.startsWith("MESSAGE") || s.startsWith("ERROR") || s.startsWith("DEBUG")) continue;
                Matcher m = MOVE_RE.matcher(s);
                if (m.matches()) {
                    int mx = Integer.parseInt(m.group(1));
                    int my = Integer.parseInt(m.group(2));
                    if (mx < 0 || my < 0 || mx >= w || my >= h) continue;
                    int pos = my * w + mx;
                    if (board[pos] != 0) continue;
                    return pos;
                }
            }
            AutoPlay.log("embryo move timeout");
            killProc();
            return -1;
        } catch (Throwable t) {
            AutoPlay.log("embryo compute err: " + t);
            killProc();
            return -1;
        }
    }
}
