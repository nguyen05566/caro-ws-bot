// JNI bridge: PikaJieQi (JieqiCore, GPL-3.0) UCI engine for GameVH Cờ Úp.
//
// UCI::loop() reads std::cin / writes std::cout globally, so the engine runs on
// a worker thread with swapped stream rbufs backed by two pipes. The Java side
// (com.autobot.NativeXQ) speaks plain UCI: setoption/position/go + reads lines
// until bestmove. All output not matching UCI replies is ignored upstream.
//
// Replicates jieqi main.cpp initialize_engine() inside the thread.

#include <jni.h>
#include <android/log.h>

#include <cerrno>
#include <cstring>
#include <mutex>
#include <poll.h>
#include <string>
#include <thread>
#include <unistd.h>

#include "bitboard.h"
#include "position.h"
#include "search.h"
#include "thread.h"
#include "uci.h"

using namespace Stockfish;

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "JieqiJNI", __VA_ARGS__)

namespace {

std::mutex g_mu;
bool       g_started = false;
int        g_fd_in_r  = -1;  // engine stdin  (read end)
int        g_fd_in_w  = -1;  // JNI writes engine commands here
int        g_fd_out_w = -1;  // engine stdout (write end)
int        g_fd_out_r = -1;  // JNI reads engine replies here
std::thread g_thread;

class InPipeBuf final : public std::streambuf {
public:
    explicit InPipeBuf(int fd) : fd_(fd) {}

protected:
    int_type underflow() override {
        char c;
        ssize_t n;
        do {
            n = ::read(fd_, &c, 1);
        } while (n < 0 && (errno == EINTR || errno == EAGAIN));
        if (n <= 0)
            return traits_type::eof();
        setg(&c, &c, &c + 1);
        return traits_type::to_int_type(c);
    }

private:
    int fd_;
};

class OutPipeBuf final : public std::streambuf {
public:
    explicit OutPipeBuf(int fd) : fd_(fd) {}

protected:
    std::streamsize xsputn(const char *s, std::streamsize n) override {
        std::streamsize done = 0;
        while (done < n) {
            ssize_t w = ::write(fd_, s + done, size_t(n - done));
            if (w < 0 && errno == EINTR) continue;
            if (w <= 0) break;
            done += w;
        }
        return done;
    }

    int_type overflow(int_type c) override {
        if (c != traits_type::eof()) {
            char ch = traits_type::to_char_type(c);
            xsputn(&ch, 1);
        }
        return c;
    }

private:
    int fd_;
};

void engineThread(int fdInR, int fdOutW) {
    InPipeBuf  inbuf(fdInR);
    OutPipeBuf outbuf(fdOutW);

    auto *oldIn  = std::cin.rdbuf(&inbuf);
    auto *oldOut = std::cout.rdbuf(&outbuf);

    char  argv0[] = "jieqi";
    char *argv[]  = {argv0, nullptr};
    int   argc    = 1;

    // Replicates jieqi main.cpp initialize_engine()
    std::cout << engine_info() << std::endl;
    CommandLine::init(argc, argv);
    UCI::init(Options);
    Tune::init();
    PSQT::init();
    Bitboards::init();
    Position::init();
    Threads.set(size_t(Options["Threads"]));
    Search::clear();
    Eval::NNUE::init();

    UCI::loop(argc, argv);

    std::cin.rdbuf(oldIn);
    std::cout.rdbuf(oldOut);
    LOGI("uci loop exited");
}

} // namespace

extern "C" {

JNIEXPORT jint JNICALL
Java_com_autobot_NativeXQ_nativeStart(JNIEnv *, jclass)
{
    std::lock_guard<std::mutex> lock(g_mu);
    if (g_started)
        return 0;
    int inPipe[2], outPipe[2];
    if (pipe(inPipe) || pipe(outPipe)) {
        LOGI("pipe failed");
        return -1;
    }
    g_fd_in_r  = inPipe[0];
    g_fd_in_w  = inPipe[1];
    g_fd_out_w = outPipe[1];
    g_fd_out_r = outPipe[0];
    g_thread   = std::thread(engineThread, inPipe[0], outPipe[1]);
    g_started  = true;
    LOGI("started");
    return 0;
}

JNIEXPORT jint JNICALL
Java_com_autobot_NativeXQ_nativeSend(JNIEnv *env, jclass, jstring line)
{
    const char *s = env->GetStringUTFChars(line, nullptr);
    std::string cmd(s);
    cmd += '\n';
    env->ReleaseStringUTFChars(line, s);
    std::lock_guard<std::mutex> lock(g_mu);
    if (g_fd_in_w < 0)
        return -1;
    ssize_t done = 0;
    while (done < (ssize_t)cmd.size()) {
        ssize_t w = ::write(g_fd_in_w, cmd.data() + done, cmd.size() - done);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) return -1;
        done += w;
    }
    return 0;
}

JNIEXPORT jstring JNICALL
Java_com_autobot_NativeXQ_nativePollLine(JNIEnv *env, jclass, jint timeoutMs)
{
    if (g_fd_out_r < 0)
        return nullptr;
    pollfd pfd {g_fd_out_r, POLLIN, 0};
    int    pr;
    int    remaining = timeoutMs;
    std::string line;
    // Read one byte at a time until newline; poll first so we honor timeout.
    for (;;) {
        if (line.empty()) {
            pr = ::poll(&pfd, 1, remaining);
            if (pr <= 0)
                return nullptr;
        }
        char c;
        ssize_t n = ::read(g_fd_out_r, &c, 1);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return nullptr;
        if (c == '\n') {
            if (line.empty()) continue; // skip empty lines
            return env->NewStringUTF(line.c_str());
        }
        line += c;
        // Non-blocking peek to batch fast output without per-byte poll cost
        pollfd peek {g_fd_out_r, POLLIN, 0};
        if (::poll(&peek, 1, 0) <= 0)
            return nullptr; // no more data right now; caller re-polls
    }
}

JNIEXPORT void JNICALL
Java_com_autobot_NativeXQ_nativeQuit(JNIEnv *, jclass)
{
    std::lock_guard<std::mutex> lock(g_mu);
    if (!g_started)
        return;
    if (g_fd_in_w >= 0) {
        const char *quit = "quit\n";
        ssize_t     w    = ::write(g_fd_in_w, quit, 5);
        (void)w;
        ::close(g_fd_in_w);
        g_fd_in_w = -1;
    }
    if (g_thread.joinable())
        g_thread.detach();
    g_started = false;
}

} // extern "C"
