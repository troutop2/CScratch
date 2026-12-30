"""C++17 event loop emitted for projects using event blocks."""

RUNTIME = r"""
#include <any>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <deque>
#include <functional>
#include <mutex>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace blockcpp {
using Clock = std::chrono::steady_clock;
using Handler = std::function<void(const std::any&)>;
struct Timer {
    std::string name;
    Clock::duration period;
    Clock::time_point next;
    std::function<void()> callback;
    bool enabled;
};
struct Runtime {
    std::mutex mutex;
    std::condition_variable wake;
    std::deque<std::pair<std::string, std::any>> messages;
    std::unordered_map<std::string, std::vector<Handler>> handlers;
    std::vector<Timer> timers;
    std::atomic<bool> running{true};
};
inline Runtime& runtime() { static Runtime r; return r; }
inline void on(const std::string& name, Handler handler) {
    auto& r = runtime();
    std::lock_guard<std::mutex> lock(r.mutex);
    r.handlers[name].push_back(std::move(handler));
}
inline void send(const std::string& name, std::any payload = {}) {
    auto& r = runtime();
    {
        std::lock_guard<std::mutex> lock(r.mutex);
        r.messages.emplace_back(name, std::move(payload));
    }
    r.wake.notify_one();
}
inline void timer(const std::string& name, double rate, std::function<void()> callback) {
    if (!std::isfinite(rate) || rate < 0.001 || rate > 10000)
        throw std::invalid_argument("Timer rate must be between 0.001 and 10000 Hz");
    auto period = std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(1.0 / rate));
    auto& r = runtime();
    {
        std::lock_guard<std::mutex> lock(r.mutex);
        r.timers.push_back({name, period, Clock::now() + period, std::move(callback), true});
    }
    r.wake.notify_one();
}
inline void enable_timer(const std::string& name, bool enabled) {
    auto& r = runtime();
    {
        std::lock_guard<std::mutex> lock(r.mutex);
        for (auto& t : r.timers) if (t.name == name) {
            t.enabled = enabled;
            if (enabled) t.next = Clock::now() + t.period;
        }
    }
    r.wake.notify_one();
}
inline void stop() {
    auto& r = runtime();
    {
        std::lock_guard<std::mutex> lock(r.mutex);
        r.running.store(false);
    }
    r.wake.notify_all();
}
inline void run() {
    auto& r = runtime();
    while (r.running.load()) {
        std::vector<std::function<void()>> callbacks;
        std::pair<std::string, std::any> message;
        std::vector<Handler> handlers;
        bool has_message = false;
        {
            std::unique_lock<std::mutex> lock(r.mutex);
            auto now = Clock::now();
            auto next = Clock::time_point::max();
            for (auto& t : r.timers) if (t.enabled) {
                if (t.next <= now) {
                    callbacks.push_back(t.callback);
                    auto missed = (now - t.next) / t.period;
                    t.next += t.period * (missed + 1);
                }
                if (t.next < next) next = t.next;
            }
            if (!r.messages.empty()) {
                message = std::move(r.messages.front());
                r.messages.pop_front();
                auto it = r.handlers.find(message.first);
                if (it != r.handlers.end()) handlers = it->second;
                has_message = true;
            }
            if (callbacks.empty() && !has_message) {
                if (!r.running.load()) return;
                if (next == Clock::time_point::max()) return;
                r.wake.wait_until(lock, next);
                continue;
            }
        }
        for (auto& cb : callbacks) { if (!r.running.load()) break; cb(); }
        if (has_message) for (auto& handler : handlers) {
            if (!r.running.load()) break;
            handler(message.second);
        }
    }
}
} // namespace blockcpp
"""
