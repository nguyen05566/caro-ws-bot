// JNI bridge: GameVH caro (15x19 freestyle) -> native Rapfi engine.
//
// The game board is 15 columns x 19 rows but Rapfi plays square boards only,
// so we run a 19x19 engine and confine play to the first 15 columns. If the
// engine ever proposes a column outside the window (rare: stones cluster near
// the played region) we fall back to a local adjacency pick inside the window.
//
// Java side (com.autobot.NativeEngine) passes the board as byte[y*cols+x]:
//   0 empty, 1 self, 2 opponent. move() returns y*cols+x or -1.

#include <jni.h>
#include <android/log.h>
#include <cstring>
#include <filesystem>
#include <memory>
#include <mutex>
#include <string>

#include "game/board.h"
#include "config.h"
#include "search/searchengine.h"
#include "search/searchcommon.h"
#include "search/searcher.h"
#include "search/searchthread.h"
#include "command/command.h"

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "RapfiJNI", __VA_ARGS__)

namespace {

std::mutex       g_mutex;
std::unique_ptr<Board> g_board;
GameRule         g_rule {Rule::FREESTYLE, GameRule::FREEOPEN};
int              g_cols = 15;
int              g_rows = 19;
int              g_engineSize = 19;
bool             g_modelLoaded = false;

// Fallback: empty cell in-window with the most occupied 8-neighbours.
int fallbackMove(const std::vector<std::vector<int>> &cell, int cols, int rows)
{
    int best = -1, bestScore = -1;
    for (int y = 0; y < rows; ++y) {
        for (int x = 0; x < cols; ++x) {
            if (cell[y][x] != 0)
                continue;
            int score = 0;
            for (int dy = -1; dy <= 1; ++dy) {
                for (int dx = -1; dx <= 1; ++dx) {
                    if (!dx && !dy)
                        continue;
                    int nx = x + dx, ny = y + dy;
                    if (nx < 0 || ny < 0 || nx >= cols || ny >= rows)
                        continue;
                    if (cell[ny][nx] != 0)
                        score += 2;
                }
            }
            // slight center preference
            int cx = std::abs(x - (cols - 1) / 2), cy = std::abs(y - (rows - 1) / 2);
            score += (cols / 2 - cx) + (rows / 2 - cy) >= 0 ? 1 : 0;
            if (score > bestScore) {
                bestScore = score;
                best      = y * cols + x;
            }
        }
    }
    return best;
}

} // namespace

extern "C" {

JNIEXPORT jint JNICALL
Java_com_autobot_NativeEngine_nativeInit(JNIEnv *env, jclass, jint engineSize, jstring modelPath)
{
    std::lock_guard<std::mutex> lock(g_mutex);
    const char *path = env->GetStringUTFChars(modelPath, nullptr);
    bool ok = Command::loadModelFromFile(std::filesystem::path(path));    env->ReleaseStringUTFChars(modelPath, path);
    if (!ok) {
        LOGI("loadModelFromFile failed");
        return -1;
    }
    g_modelLoaded = true;
    g_engineSize  = engineSize;
    Config::GeneralCfg.defaultThreadNum      = 4;
    LOGI("init ok size=%d", engineSize);
    return 0;
}

JNIEXPORT jint JNICALL
Java_com_autobot_NativeEngine_nativeSetBoard(JNIEnv *env, jclass, jbyteArray jboard, jint cols, jint rows, jint me)
{
    std::lock_guard<std::mutex> lock(g_mutex);
    if (!g_modelLoaded)
        return -1;
    jsize  len  = env->GetArrayLength(jboard);
    jbyte *arr  = env->GetByteArrayElements(jboard, nullptr);
    g_cols      = cols;
    g_rows      = rows;

    g_board = std::make_unique<Board>(g_engineSize, Config::GeneralCfg.defaultCandidateRange);
    g_board->newGame(g_rule);

    int selfCount = 0, oppoCount = 0;
    for (int y = 0; y < rows; ++y)
        for (int x = 0; x < cols; ++x) {
            int v = arr[y * cols + x];
            if (v == 1) selfCount++;
            else if (v == 2) oppoCount++;
        }

    // Determine colors by stone counts: the side to move (we are called only
    // when it is our turn) either has as many stones as the opponent (we are
    // black) or one fewer (we are white).
    Color selfColor;
    if (selfCount == oppoCount || selfCount == oppoCount + 1)
        selfColor = BLACK;
    else
        selfColor = WHITE;
    int blackMarker = (selfColor == BLACK) ? 1 : 2;

    // Place all black stones first, then all white stones; a PASS bridges the
    // color groups when the counts are uneven.
    auto place = [&](int marker, Color color) -> bool {
        int guard = 0;
        for (int y = 0; y < rows; ++y) {
            for (int x = 0; x < cols; ++x) {
                if (arr[y * cols + x] != marker)
                    continue;
                while (g_board->sideToMove() != color && guard++ < 2) {
                    g_board->move(g_rule, Pos::PASS);
                }
                Pos pos(x, y);
                if (!g_board->isLegal(pos))
                    return false;
                g_board->move(g_rule, pos);
            }
        }
        return true;
    };
    (void)me;
    if (!place(blackMarker, BLACK) || !place(3 - blackMarker, WHITE)) {
        env->ReleaseByteArrayElements(jboard, arr, JNI_ABORT);
        return -1;
    }
    env->ReleaseByteArrayElements(jboard, arr, JNI_ABORT);
    return 0;
}

JNIEXPORT jint JNICALL
Java_com_autobot_NativeEngine_nativeMove(JNIEnv *, jclass, jint turnTimeMs)
{
    std::lock_guard<std::mutex> lock(g_mutex);
    if (!g_board || !g_modelLoaded)
        return -1;

    Search::SearchOptions opts;
    opts.rule                = g_rule;
    opts.timeLimit           = true;
    opts.turnTime            = turnTimeMs;
    opts.matchTime           = 0;
    opts.timeLeft            = 0;
    opts.pondering           = false;
    opts.multiPV             = 1;
    opts.infoMode            = Search::SearchOptions::INFO_NONE;
    opts.disableOpeningQuery = true;

    if (Search::Engine.ctx.inPonder) {
        Search::Engine.stopThinking();
        Search::Engine.waitForIdle();
    }
    Search::Engine.startThinking(*g_board, opts, false, [] {});
    Search::Engine.waitForIdle();

    auto &root = Search::Engine.main()->rootMoves;
    if (root.empty())
        return -1;
    Pos m = root[0].pv[0];
    if (m == Pos::PASS)
        return -1;

    int x = m.x(), y = m.y();
    if (x < 0 || y < 0 || x >= g_cols || y >= g_rows) {
        LOGI("engine move outside window (%d,%d) -> fallback", x, y);
        // rebuild the window matrix for the fallback picker
        std::vector<std::vector<int>> cell(g_rows, std::vector<int>(g_cols, 0));
        for (int yy = 0; yy < g_rows; ++yy)
            for (int xx = 0; xx < g_cols; ++xx)
                cell[yy][xx] = g_board->get(Pos(xx, yy)) == Color::EMPTY ? 0 : 1;
        int fb = fallbackMove(cell, g_cols, g_rows);
        return fb;
    }
    return y * g_cols + x;
}

JNIEXPORT void JNICALL
Java_com_autobot_NativeEngine_nativeNewGame(JNIEnv *, jclass)
{
    std::lock_guard<std::mutex> lock(g_mutex);
    Search::Engine.stopThinking();
    Search::Engine.waitForIdle();
    if (Search::Engine.main())
        Search::Engine.main()->clear();
    g_board.reset();
}

} // extern "C"
