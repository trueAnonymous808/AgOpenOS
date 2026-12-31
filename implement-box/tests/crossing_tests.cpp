// The meeting point of the ISOBUS cable and the network cable, with a cable that is none. On Linux also with real sockets
#include "crossing.hpp"
#include "guests.hpp"

#include <algorithm>
#include <chrono>
#include <iostream>

#ifdef __linux__
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

using box::Crossing;
using Door = box::Crossing::Door;

static int failed = 0;
#define CHECK(what) \
	do \
	{ \
		if (!(what)) \
		{ \
			failed++; \
			std::cout << __FILE__ << ":" << __LINE__ << ": " << #what << std::endl; \
		} \
	} while (false)

static constexpr std::uint32_t ASKED = 0x18EAFFFE; ///< All are to tell their addresses

static std::uint64_t now_ms()
{
	return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count());
}

static void rest(int ms)
{
	std::this_thread::sleep_for(std::chrono::milliseconds(ms));
}

static bool soon(const std::function<bool()> &it, std::uint64_t ms = 2000)
{
	for (const std::uint64_t until = now_ms() + ms; now_ms() < until; rest(1))
	{
		if (it())
		{
			return true;
		}
	}
	return it();
}

static isobus::CANMessageFrame frame(std::uint32_t id, std::uint8_t first = 0)
{
	isobus::CANMessageFrame it = {};
	it.isExtendedFrame = true;
	it.identifier = id;
	it.dataLength = 8;
	it.data[0] = first;
	return it;
}

class Cable : public isobus::CANHardwarePlugin
{
public:
	std::string get_name() const override { return "none"; }
	bool get_is_valid() const override { return opened; }
	void open() override { opened = true; }
	void close() override { opened = false; }

	bool read_frame(isobus::CANMessageFrame &it) override
	{
		const std::lock_guard<std::mutex> mine(lock);
		if (coming.empty())
		{
			return false;
		}
		it = coming.front();
		coming.pop_front();
		return true;
	}

	bool write_frame(const isobus::CANMessageFrame &it) override
	{
		tried++;
		if (deaf)
		{
			rest(20);
			return false;
		}
		const std::lock_guard<std::mutex> mine(lock);
		gone.push_back(it);
		return true;
	}

	void comes(const isobus::CANMessageFrame &it)
	{
		const std::lock_guard<std::mutex> mine(lock);
		coming.push_back(it);
	}

	int count(std::uint32_t id)
	{
		const std::lock_guard<std::mutex> mine(lock);
		return static_cast<int>(std::count_if(gone.begin(), gone.end(), [id](const isobus::CANMessageFrame &it) { return id == it.identifier; }));
	}

	std::vector<int> firsts(std::uint32_t id)
	{
		const std::lock_guard<std::mutex> mine(lock);
		std::vector<int> all;
		for (const auto &it : gone)
		{
			if (id == it.identifier)
			{
				all.push_back(it.data[0]);
			}
		}
		return all;
	}

	std::atomic_bool deaf{ false }, opened{ false };
	std::atomic_int tried{ 0 };

private:
	std::mutex lock;
	std::deque<isobus::CANMessageFrame> coming;
	std::vector<isobus::CANMessageFrame> gone;
};

/// What the library does: it takes all that comes for the box
class Reader
{
public:
	explicit Reader(Crossing &crossing) :
	  thread([this, &crossing]() {
		  while (!ends)
		  {
			  isobus::CANMessageFrame it = {};
			  if (crossing.read_frame(it))
			  {
				  const std::lock_guard<std::mutex> mine(lock);
				  got.push_back(it.identifier);
			  }
		  }
	  })
	{
	}

	~Reader()
	{
		ends = true;
		thread.join();
	}

	int count(std::uint32_t id)
	{
		const std::lock_guard<std::mutex> mine(lock);
		return static_cast<int>(std::count(got.begin(), got.end(), id));
	}

private:
	std::atomic_bool ends{ false };
	std::mutex lock;
	std::vector<std::uint32_t> got;
	std::thread thread;
};

static std::string adapter_says(std::uint32_t id, std::uint8_t first = 0)
{
	std::string out;
	aow::link::Frame it;
	it.extended = true;
	it.id = id;
	it.len = 8;
	it.data[0] = first;
	aow::proemion::putFramePdu(out, it);
	return out;
}

static std::string screen_says(std::uint32_t id)
{
	std::string out;
	aow::link::Frame it;
	it.extended = true;
	it.id = id;
	it.len = 8;
	aow::link::putFrame(out, it);
	return out;
}

static std::string hello()
{
	std::string out, body(aow::link::kMagic, 4);
	body += static_cast<char>(aow::link::kVersion);
	body += static_cast<char>(aow::link::Control);
	aow::link::putStr(body, "screen");
	aow::link::putMessage(out, aow::link::Hello, body);
	return out;
}

static int times_in(const std::string &all, const std::string &one)
{
	int n = 0;
	for (std::size_t at = all.find(one); std::string::npos != at; at = all.find(one, at + 1))
	{
		n++;
	}
	return n;
}

static int adapter_hears(const std::string &all, std::uint32_t id)
{
	std::string head{ 2 };
	for (int i = 3; i >= 0; i--)
	{
		head += static_cast<char>((id >> (8 * i)) & 0xFF);
	}
	return times_in(all, head);
}

static int screen_hears(const std::string &all, std::uint32_t id)
{
	std::string head{ 0, 1 }; // the channel, and that it has 29 bits
	for (int i = 0; i < 4; i++)
	{
		head += static_cast<char>((id >> (8 * i)) & 0xFF);
	}
	return times_in(all, head);
}

/// Somebody who came, without a socket
struct Guest
{
	Guest(Crossing &crossingToUse, Door door, int numberToUse) :
	  crossing(crossingToUse), number(numberToUse)
	{
		crossing.came(door, number, "somebody");
		if (Door::Screen == door)
		{
			says(hello());
		}
	}

	void says(const std::string &what)
	{
		crossing.said(number, reinterpret_cast<const std::uint8_t *>(what.data()), what.size());
	}

	const std::string &hears()
	{
		crossing.tell(number, [this](const char *data, std::size_t size) {
			heard.append(data, size);
			return size;
		});
		return heard;
	}

	Crossing &crossing;
	const int number;
	std::string heard;
};

static Crossing::Times quick()
{
	Crossing::Times it;
	it.cable = 60;
	it.again = 150;
	it.meet = 50;
	it.silent = 400;
	return it;
}

static void everybody_hears_the_others()
{
	const auto cable = std::make_shared<Cable>();
	Crossing crossing(cable, "box", nullptr, quick());
	CHECK(!crossing.get_is_valid());
	crossing.open();
	CHECK(crossing.get_is_valid());
	Reader box(crossing);
	Guest adapter(crossing, Door::Adapter, 11), second(crossing, Door::Adapter, 12), screen(crossing, Door::Screen, 13);
	crossing.update();

	CHECK(crossing.write_frame(frame(0x1801)));
	CHECK(soon([&]() { return 1 == cable->count(0x1801); }));
	adapter.says(adapter_says(0x1802));
	screen.says(screen_says(0x1803));
	crossing.update();
	cable->comes(frame(0x1804));
	CHECK(soon([&]() { return (1 == box.count(0x1804)) && (1 == cable->count(0x1802)) && (1 == cable->count(0x1803)) && (1 == box.count(0x1803)); }));
	CHECK((0 == box.count(0x1801)) && (1 == box.count(0x1802)) && (0 == cable->count(0x1804)));
	CHECK((1 == adapter_hears(adapter.hears(), 0x1801)) && (0 == adapter_hears(adapter.hears(), 0x1802)) && (1 == adapter_hears(adapter.hears(), 0x1803)) && (1 == adapter_hears(adapter.hears(), 0x1804)));
	CHECK((1 == adapter_hears(second.hears(), 0x1801)) && (1 == adapter_hears(second.hears(), 0x1802)) && (1 == adapter_hears(second.hears(), 0x1803)));
	CHECK((1 == screen_hears(screen.hears(), 0x1801)) && (1 == screen_hears(screen.hears(), 0x1802)) && (0 == screen_hears(screen.hears(), 0x1803)) && (1 == screen_hears(screen.hears(), 0x1804)));

	// The adapter of the task controller begins with the speed of the bus, and goes away without an answer
	std::string speed;
	aow::proemion::putPdu(speed, aow::proemion::SetBitrate, std::string(1, 4));
	adapter.heard.clear();
	adapter.says(speed);
	CHECK(adapter.hears() == speed);
	crossing.close();
	CHECK(!crossing.get_is_valid() && !cable->opened);
}

static void who_comes_gets_to_know_all()
{
	const auto cable = std::make_shared<Cable>();
	Crossing crossing(cable, "box", nullptr, quick());
	crossing.open();
	Reader box(crossing);
	rest(100);
	CHECK((0 == cable->count(ASKED)) && (0 == box.count(ASKED)));
	Guest adapter(crossing, Door::Adapter, 1);
	crossing.update();
	CHECK(0 == adapter_hears(adapter.hears(), ASKED)); // not at once: it still agrees on the speed
	CHECK(soon([&]() { crossing.update(); return (1 == cable->count(ASKED)) && (1 == box.count(ASKED)) && (1 == adapter_hears(adapter.hears(), ASKED)); }));
	rest(100);
	crossing.update();
	CHECK(1 == cable->count(ASKED));
}

static void nobody_on_the_cable()
{
	const auto cable = std::make_shared<Cable>();
	Crossing crossing(cable, "box", nullptr, quick());
	crossing.open();
	Reader box(crossing);
	Guest adapter(crossing, Door::Adapter, 1);
	cable->deaf = true;
	CHECK(crossing.write_frame(frame(0x1900, 1)));
	rest(150); // it notices
	const std::uint64_t begun = now_ms();
	const int tried = cable->tried;
	std::uint64_t longest = 0; // without the rests, which are longer than they should be on some computers
	for (int i = 0; i < 200; i++)
	{
		const std::uint64_t before = now_ms();
		CHECK(crossing.write_frame(frame(0x1901, static_cast<std::uint8_t>(i))));
		adapter.says(adapter_says(0x1902));
		crossing.update();
		longest = std::max(longest, now_ms() - before);
		rest(2);
	}
	const auto took = now_ms() - begun;
	CHECK(longest < 20); // nobody waits for the cable, which takes 20 ms to say no
	CHECK((200 == adapter_hears(adapter.hears(), 0x1901)) && soon([&]() { return 200 == box.count(0x1902); }));
	CHECK((cable->tried > tried) && (cable->tried - tried <= static_cast<int>(took / 150) + 1));

	// Somebody is there again: nothing old comes, and all tell their addresses
	const int asked = box.count(ASKED);
	cable->deaf = false;
	std::uint8_t last = 200;
	CHECK(soon([&]() { crossing.write_frame(frame(0x1901, last)); rest(20); last = static_cast<std::uint8_t>(last + (last < 255)); return cable->count(ASKED) > 0; }));
	CHECK((asked + 1 == box.count(ASKED)) && soon([&]() { return adapter_hears(adapter.hears(), ASKED) == asked + 1; }));
	const std::vector<int> came = cable->firsts(0x1901);
	CHECK(!came.empty() && (came.front() >= 199) && (0 == cable->count(0x1900)));
	CHECK(crossing.write_frame(frame(0x1903)) && soon([&]() { return 1 == cable->count(0x1903); }));
}

static void a_full_cable()
{
	// As fast as the box and a guest can: in order, and nothing is lost
	class Slow : public Cable
	{
	public:
		bool write_frame(const isobus::CANMessageFrame &it) override
		{
			return (0 != (++calls % 3)) && Cable::write_frame(it); // its own queue is full now and then
		}
		int calls = 0;
	};
	const auto cable = std::make_shared<Slow>();
	Crossing crossing(cable, "box", nullptr, quick());
	crossing.open();
	Reader box(crossing);
	for (int i = 0; i < 1000; i++)
	{
		CHECK(crossing.write_frame(frame(0x1A00, static_cast<std::uint8_t>(i))));
	}
	CHECK(soon([&]() { return 1000 == cable->count(0x1A00); }));
	const std::vector<int> came = cable->firsts(0x1A00);
	for (std::size_t i = 0; i < came.size(); i++)
	{
		CHECK(static_cast<int>(i % 256) == came[i]);
	}
}

static void who_has_to_go()
{
	Crossing crossing(nullptr, "box", nullptr, quick()); // only the network
	crossing.open();
	Reader box(crossing);
	Guest silent(crossing, Door::Adapter, 1), talks(crossing, Door::Adapter, 2), screen(crossing, Door::Screen, 3);
	std::vector<int> gone;
	const auto look = [&]() {
		crossing.update();
		for (const auto &one : crossing.dismissed())
		{
			gone.push_back(one.first);
		}
	};
	for (int i = 0; i < 30; i++)
	{
		talks.says(adapter_says(0x1B00));
		screen.says(screen_says(0x1B01));
		look();
		rest(20);
	}
	CHECK(std::vector<int>({ 1 }) == gone); // its cable was pulled, as far as anybody can tell
	CHECK((30 == box.count(0x1B00)) && (30 == box.count(0x1B01)));
	CHECK((30 == screen_hears(screen.hears(), 0x1B00)) && (30 == adapter_hears(talks.hears(), 0x1B01)));

	// One that takes nothing does not eat up the memory
	gone.clear();
	std::size_t most = 0;
	for (int i = 0; (i < 4000) && gone.empty(); i++)
	{
		crossing.write_frame(frame(0x1B02));
		crossing.tell(2, [&most](const char *, std::size_t size) { most = std::max(most, size); return std::size_t(0); });
		screen.hears();
		look();
	}
	CHECK((std::vector<int>({ 2 }) == gone) && (most < 17000));

	// The network cable is out
	gone.clear();
	crossing.all_left("no network");
	look();
	CHECK(std::vector<int>({ 3 }) == gone);
	Guest again(crossing, Door::Adapter, 1); // the same number once more
	CHECK(crossing.write_frame(frame(0x1B03)) && (1 == adapter_hears(again.hears(), 0x1B03)));
}

/// A guest says as much as there is room for, for a while. @returns how many frames that were
static int talks_fast(Crossing &crossing, Guest &guest, const std::string &one, std::uint64_t ms)
{
	std::string many;
	for (int i = 0; i < 50; i++)
	{
		many += one;
	}
	int n = 0;
	for (const std::uint64_t until = now_ms() + ms; (now_ms() < until) && (n < 20000);)
	{
		if (crossing.takes(guest.number))
		{
			guest.says(many);
			n += 50;
		}
		else
		{
			rest(1);
		}
		crossing.update();
	}
	return n;
}

static void who_talks_too_fast()
{
	// A network cable takes a hundred times as much as an ISOBUS cable. What is said faster than it can go on has to wait where it is
	{
		Crossing crossing(nullptr, "box", nullptr, quick());
		crossing.open(); // and the box is busy with something else
		Guest adapter(crossing, Door::Adapter, 1), screen(crossing, Door::Screen, 2);
		CHECK(talks_fast(crossing, adapter, adapter_says(0x1D00), 50) <= 200);
		CHECK(talks_fast(crossing, screen, screen_says(0x1D01), 50) <= 100);
	}
	{
		Crossing crossing(nullptr, "box", nullptr, quick());
		crossing.open();
		Reader box(crossing);
		Guest adapter(crossing, Door::Adapter, 1), screen(crossing, Door::Screen, 2);
		std::size_t waits = 0;
		const int said = talks_fast(crossing, adapter, adapter_says(0x1D02), 200);
		crossing.tell(2, [&waits](const char *, std::size_t size) { waits = size; return std::size_t(0); });
		CHECK((said > 100) && (waits > 4000) && (waits < 12000)); // the screen is slower than the task controller
		CHECK(crossing.takes(2)); // and may say that it is there
		CHECK(!crossing.takes(1));
		CHECK(crossing.dismissed().empty());
		CHECK(said == screen_hears(screen.hears(), 0x1D02));
		CHECK(crossing.takes(1) && soon([&]() { return said == box.count(0x1D02); }));
	}
}

static void another_network()
{
	const std::vector<std::uint8_t> agio = { 0x80, 0x81, 0x7F, 201, 5, 201, 201, 10, 0, 7, 0x47 };
	const auto it = box::new_network(agio.data(), agio.size());
	CHECK(it && ((std::array<std::uint8_t, 3>{ 10, 0, 7 }) == *it));
	for (std::size_t n = 0; n < agio.size(); n++)
	{
		CHECK(!box::new_network(agio.data(), n));
	}
	for (std::size_t n = 0; n < 7; n++)
	{
		std::vector<std::uint8_t> other = agio;
		other[n] ^= 1;
		CHECK(!box::new_network(other.data(), other.size()));
	}
	for (const std::uint8_t first : { 0, 127, 224, 255 })
	{
		std::vector<std::uint8_t> other = agio;
		other[7] = first;
		CHECK(!box::new_network(other.data(), other.size()));
	}
}

#ifdef __linux__
class Caller
{
public:
	explicit Caller(std::uint16_t port) :
	  s(socket(AF_INET, SOCK_STREAM, 0))
	{
		sockaddr_in to = {};
		to.sin_family = AF_INET;
		to.sin_port = htons(port);
		to.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
		CHECK(0 == connect(s, reinterpret_cast<const sockaddr *>(&to), sizeof(to)));
	}
	~Caller() { hang_up(); }

	void hang_up()
	{
		if (s >= 0)
		{
			::close(s);
			s = -1;
		}
	}

	void says(const std::string &what) { CHECK(static_cast<ssize_t>(what.size()) == send(s, what.data(), what.size(), MSG_NOSIGNAL)); }

	/// @returns whether it is still connected
	bool listens()
	{
		char data[4096];
		const ssize_t got = recv(s, data, sizeof(data), MSG_DONTWAIT);
		heard.append(data, (got > 0) ? static_cast<std::size_t>(got) : 0);
		return (got > 0) || ((got < 0) && (EAGAIN == errno));
	}

	int s;
	std::string heard;
};

static void over_sockets()
{
	const auto cable = std::make_shared<Cable>();
	Crossing crossing(cable, "box", nullptr, quick());
	crossing.open();
	Reader box(crossing);
	std::atomic_bool ends{ false };
	std::atomic_bool pulled{ false };
	box::Guests guests(crossing, 0, 0);
	CHECK(guests.ready());
	const std::uint16_t door = guests.port(Door::Adapter), other = guests.port(Door::Screen);
	std::thread network([&]() {
		while (!ends)
		{
			guests.update();
			if (pulled.exchange(false))
			{
				crossing.all_left("no network");
			}
		}
	});
	{
		Caller adapter(door), screen(other);
		screen.says(hello());
		adapter.says(adapter_says(0x1C01).substr(0, 5)); // in pieces
		rest(20);
		adapter.says(adapter_says(0x1C01).substr(5));
		CHECK(soon([&]() { return (1 == cable->count(0x1C01)) && (1 == box.count(0x1C01)); }));
		CHECK(soon([&]() { return screen.listens() && (1 == screen_hears(screen.heard, 0x1C01)); }));
		for (int i = 0; i < 500; i++)
		{
			crossing.write_frame(frame(0x1C02));
		}
		CHECK(soon([&]() { return adapter.listens() && (500 == adapter_hears(adapter.heard, 0x1C02)); }));
		const std::uint64_t asked = now_ms();
		adapter.says(adapter_says(0x1C03));
		CHECK(soon([&]() { return screen.listens() && (1 == screen_hears(screen.heard, 0x1C03)); }));
		CHECK(now_ms() - asked < 50);

		Caller late(other); // the same place is taken, and it is told by whom
		late.says(hello());
		CHECK(soon([&]() { return !late.listens(); }) && (std::string::npos != late.heard.find("in use by screen")));
		pulled = true;
		CHECK(soon([&]() { return !adapter.listens() && !screen.listens(); }));
	}
	{
		Caller adapter(door); // and it comes again, and hangs up by itself
		adapter.says(adapter_says(0x1C04));
		CHECK(soon([&]() { return 1 == cable->count(0x1C04); }));
		adapter.hang_up();
		rest(50);
		Caller silent(door);
		CHECK(soon([&]() { return !silent.listens(); }));
	}
	ends = true;
	network.join();
}
#endif

int main()
{
	everybody_hears_the_others();
	who_comes_gets_to_know_all();
	nobody_on_the_cable();
	a_full_cable();
	who_has_to_go();
	who_talks_too_fast();
	another_network();
#ifdef __linux__
	over_sockets();
#endif
	std::cout << (failed ? "FAILED" : "all right") << std::endl;
	return failed ? 1 : 0;
}
