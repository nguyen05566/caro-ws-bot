.class public Lcom/autobot/NativeEngine;
.super Ljava/lang/Object;
.source "NativeEngine.java"

# Native Rapfi engine bridge for GameVH caro (15x19 freestyle).
# ensure() loads libgomoku.so, extracts assets/rapfi_model.bin to filesDir and
# inits a 19x19 board (the game window is the first 15 columns).
# computeMove() maps the AutoPlay board bytes (0 empty, 1 self, 2 opponent) to
# the engine and returns a move as index y*cols+x, or -1 on failure.

.field private static ready:Z
.field private static tried:Z


.method static constructor <clinit>()V
    .locals 1

    const/4 v0, 0x0

    sput-boolean v0, Lcom/autobot/NativeEngine;->tried:Z

    sput-boolean v0, Lcom/autobot/NativeEngine;->ready:Z

    return-void
.end method


.method public static available()Z
    .locals 1

    sget-boolean v0, Lcom/autobot/NativeEngine;->ready:Z

    return v0
.end method


.method public static ensure(Landroid/content/Context;III)Z
    .locals 6

    :try_start_0
    sget-boolean v0, Lcom/autobot/NativeEngine;->tried:Z
    if-nez v0, :cond_ok

    const/4 v0, 0x1

    sput-boolean v0, Lcom/autobot/NativeEngine;->tried:Z

    const-string v0, "gomoku"

    invoke-static {v0}, Ljava/lang/System;->loadLibrary(Ljava/lang/String;)V

    invoke-virtual {p0}, Landroid/content/Context;->getFilesDir()Ljava/io/File;

    move-result-object v1

    new-instance v2, Ljava/io/File;

    const-string v0, "rapfi_model.bin"

    invoke-direct {v2, v1, v0}, Ljava/io/File;-><init>(Ljava/io/File;Ljava/lang/String;)V

    invoke-virtual {v2}, Ljava/io/File;->exists()Z

    move-result v0

    if-eqz v0, :cond_extract

    goto :goto_load

    :cond_extract
    invoke-virtual {p0}, Landroid/content/Context;->getAssets()Landroid/content/res/AssetManager;

    move-result-object v3

    const-string v0, "rapfi_model.bin"

    invoke-virtual {v3, v0}, Landroid/content/res/AssetManager;->open(Ljava/lang/String;)Ljava/io/InputStream;

    move-result-object v3

    new-instance v4, Ljava/io/FileOutputStream;

    invoke-direct {v4, v2}, Ljava/io/FileOutputStream;-><init>(Ljava/io/File;)V

    const/16 v0, 0x2000

    new-array v1, v0, [B

    :goto_read
    invoke-virtual {v3, v1}, Ljava/io/InputStream;->read([B)I

    move-result v0

    if-gtz v0, :cond_write

    goto :goto_eof

    :cond_write
    const/4 v5, 0x0

    invoke-virtual {v4, v1, v5, v0}, Ljava/io/FileOutputStream;->write([BII)V

    goto :goto_read

    :goto_eof
    invoke-virtual {v3}, Ljava/io/InputStream;->close()V

    invoke-virtual {v4}, Ljava/io/FileOutputStream;->close()V

    :goto_load
    invoke-virtual {v2}, Ljava/io/File;->getAbsolutePath()Ljava/lang/String;

    move-result-object v0

    const/16 v1, 0x13

    invoke-static {v1, v0}, Lcom/autobot/NativeEngine;->nativeInit(ILjava/lang/String;)I

    move-result v0

    if-eqz v0, :cond_fail

    const/4 v0, 0x1

    sput-boolean v0, Lcom/autobot/NativeEngine;->ready:Z

    goto :cond_ret

    :cond_fail
    const/4 v0, 0x0

    sput-boolean v0, Lcom/autobot/NativeEngine;->ready:Z

    :cond_ok
    :cond_ret
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :cond_catch

    sget-boolean v0, Lcom/autobot/NativeEngine;->ready:Z

    return v0

    :cond_catch
    move-exception v0

    const/4 v1, 0x0

    sput-boolean v1, Lcom/autobot/NativeEngine;->ready:Z

    new-instance v1, Ljava/lang/StringBuilder;

    invoke-direct {v1}, Ljava/lang/StringBuilder;-><init>()V

    const-string v2, "native engine init err: "

    invoke-virtual {v1, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, v0}, Ljava/lang/StringBuilder;->append(Ljava/lang/Object;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v1

    invoke-static {v1}, Lcom/autobot/AutoPlay;->log(Ljava/lang/String;)V

    sget-boolean v0, Lcom/autobot/NativeEngine;->ready:Z

    return v0
.end method


.method public static computeMove([BIIII)I
    .locals 1

    invoke-static {p0, p1, p2, p3}, Lcom/autobot/NativeEngine;->setBoard([BIII)I

    move-result v0

    if-eqz v0, :cond_neg

    invoke-static {p4}, Lcom/autobot/NativeEngine;->move(I)I

    move-result v0

    return v0

    :cond_neg
    const/4 v0, -0x1

    return v0
.end method


.method public static native init(ILjava/lang/String;)I
.end method


.method public static native setBoard([BIII)I
.end method


.method public static native move(I)I
.end method


.method public static native newGame()V
.end method
