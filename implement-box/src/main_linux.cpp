// The box as a program under Linux, on a CAN card: for trials without a board. What its relays do stands in a file.
//
//   implement-box can1 [--dir /run/box] [--serial 1] [--board 1] [--outputs 8]       a box of several boards: the others run beside it, as 2 to 4
//   implement-box can1 --network 30000,2323      it can be reached over the network too, at these two ports
//
// <dir>/log       a JSON object in a line, with the seconds of CLOCK_MONOTONIC: "power on" with the sections from left to right
//                 as [middle, width] in mm, and "relays", the first one on the left
// <dir>/orders    a pipe: "contact 0|1", the switch for "lowered"; "broken 0|1", its relays do not answer; "loose 3", "short 3",
//                 "stuck 3", "fine 3": what is wrong with the wire of its third output, as our own board would notice; "sensor 1200", what the
//                 sensor for the pressure gives, in 0.01 mA; "regulator 7", a made-up sprayer hangs on it, whose seventh output brings more
//                 pressure and the eighth less, with a sensor for 10 bar. The log tells its pressure then;
//                 "seeder 300", a made-up seeder, whose metering shaft gives 300 g with every turn and has 20 impulses in one; "stuck_shaft 1",
//                 it does not turn any more; "gate 5", a made-up spreader, whose fifth output opens its gate and the sixth shuts it. The log
//                 tells what they do, and how many kilograms have come out with all sections open
// <dir>/settings  its memory
#include "box.hpp"
#include "guests.hpp"
#include "helper.hpp"

#include "agiso_implement/implement_runtime.hpp"
#include "isobus/hardware_integration/can_hardware_interface.hpp"
#include "isobus/hardware_integration/socket_can_interface.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdlib>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <mutex>
#include <sstream>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>

namespace
{
	std::atomic_bool running{ true };

	double now()
	{
		return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
	}

	/// A CAN card that comes back. The library's own closes when the card goes down or is pulled, and stays closed
	class Card : public isobus::CANHardwarePlugin
	{
	public:
		explicit Card(const std::string &name) :
		  card(name)
		{
		}

		std::string get_name() const override { return card.get_name(); }
		bool get_is_valid() const override { return wanted; }

		void open() override
		{
			card.open();
			wanted = card.get_is_valid(); // there has to be one at the start
		}

		void close() override
		{
			wanted = false;
			card.close();
		}

		bool read_frame(isobus::CANMessageFrame &frame) override
		{
			if (!card.get_is_valid())
			{
				std::this_thread::sleep_for(std::chrono::milliseconds(500));
				const std::lock_guard<std::mutex> lock(opening);
				card.open();
			}
			return card.get_is_valid() && card.read_frame(frame);
		}

		bool write_frame(const isobus::CANMessageFrame &frame) override
		{
			const std::lock_guard<std::mutex> lock(opening);
			return card.get_is_valid() && card.write_frame(frame);
		}

	private:
		isobus::SocketCANInterface card;
		std::mutex opening; ///< It is read and written by two threads
		std::atomic_bool wanted{ false };
	};

	class LinuxBoard : public box::Board
	{
	public:
		LinuxBoard(std::string dirToUse, std::uint32_t serialToUse, std::size_t outputsToUse) :
		  dir(std::move(dirToUse)), number(serialToUse), many(outputsToUse)
		{
			mkdir(dir.c_str(), 0755);
			log.open(dir + "/log", std::ios::app);
			mkfifo((dir + "/orders").c_str(), 0644);
			orders = open((dir + "/orders").c_str(), O_RDWR | O_NONBLOCK | O_CLOEXEC);
		}

		void write(const std::string &what, const std::string &more)
		{
			log << std::fixed << std::setprecision(3) << "{\"t\": " << now() << ", \"what\": \"" << what << "\", " << more << "}" << std::endl;
		}

		std::uint32_t serial() const override { return number; }
		std::size_t outputs() const override { return many; }
		box::Fault fault(std::size_t output) const override { return (output < faults.size()) ? faults[output] : box::Fault::None; }

		bool relays(std::uint16_t on) override
		{
			if (!broken && (on != last))
			{
				last = on;
				std::string text;
				for (std::size_t i = 0; i < many; i++)
				{
					text += ((on >> i) & 1U) ? '1' : '0';
				}
				write("relays", "\"on\": \"" + text + "\"");
			}
			return !broken;
		}

		/// Without an order for it there is none, as on a board that can not measure
		std::optional<float> sensor_ma() override
		{
			listen();
			const double t = now(), passed = std::min(t - turned, 0.1);
			turned = t;
			if (0 != regulator)
			{
				root = std::clamp(root + 0.35 * passed * (static_cast<int>((last >> (regulator - 1)) & 1U) - static_cast<int>((last >> regulator) & 1U)), 0.3, 3.0);
				sensor = static_cast<float>(4 + 1.6 * root * root);
				if (t - told > 0.25)
				{
					told = t;
					write("pressure", "\"bar\": " + std::to_string(root * root));
				}
			}
			return sensor;
		}

		std::optional<box::Impulses> impulses() override
		{
			machine();
			return (turn_kg > 0) ? std::optional<box::Impulses>(felt) : std::nullopt;
		}

		std::optional<float> gate_v() override
		{
			machine();
			return (0 != gate) ? std::optional<float>(static_cast<float>(0.5 + 4 * open_part)) : std::nullopt;
		}

		void shaft(float part) override { driven = part; }

		/// A hydraulic motor that begins to turn at a fifth, and does 150 turns a minute; a gate that gives 400 kg in a minute when it is wide open
		void machine()
		{
			const double t = now(), passed = std::min(t - moved, 0.1);
			moved = t;
			if (turn_kg > 0)
			{
				rpm = stuck_shaft ? 0 : rpm + (150 * std::max(0.0, driven - 0.2) / 0.8 - rpm) * std::min(1.0, passed / 0.3);
				const double before = std::floor(turned_shaft * 20);
				turned_shaft += rpm / 60 * passed;
				const double after = std::floor(turned_shaft * 20);
				if (after > before)
				{
					felt.count += static_cast<std::uint32_t>(after - before);
					const double since = (turned_shaft * 20 - after) / (rpm / 60 * 20); // the last one came that long ago
					felt.last_us = static_cast<std::uint32_t>(static_cast<std::uint64_t>((t - since) * 1e6));
				}
				kilos += rpm / 60 * passed * turn_kg;
			}
			if (0 != gate)
			{
				open_part = std::clamp(open_part + passed / 8 * (static_cast<int>((last >> (gate - 1)) & 1U) - static_cast<int>((last >> gate) & 1U)), 0.0, 1.0);
				flow = 400 * std::pow(open_part, 1.4);
				kilos += (0 != (last & 1U)) ? flow / 60 * passed : 0; // the first section is open
			}
			if (((turn_kg > 0) || (0 != gate)) && (t - said > 0.25))
			{
				said = t;
				write("grains", "\"rpm\": " + std::to_string(rpm) + ", \"turned\": " + std::to_string(turned_shaft) + ", \"open\": " + std::to_string(open_part) + ", \"kg_min\": " + std::to_string(flow) +
					", \"kg\": " + std::to_string(kilos));
			}
		}

		bool contact() override
		{
			listen();
			return closed;
		}

		/// The box asks for the contact only if it is set up to have one, but for the sensor always
		void listen()
		{
			char text[256];
			const auto n = read(orders, text, sizeof(text));
			std::istringstream lines(std::string(text, n > 0 ? static_cast<std::size_t>(n) : 0));
			std::string what;
			int value = 0;
			while (lines >> what >> value)
			{
				closed = ("contact" == what) ? (0 != value) : closed;
				broken = ("broken" == what) ? (0 != value) : broken;
				if ("sensor" == what)
				{
					sensor = static_cast<float>(value) / 100.0f;
					regulator = 0;
				}
				regulator = (("regulator" == what) && (value >= 1) && (static_cast<std::size_t>(value) < many)) ? static_cast<std::size_t>(value) : regulator;
				if ("seeder" == what)
				{
					turn_kg = value / 1000.0;
				}
				stuck_shaft = ("stuck_shaft" == what) ? (0 != value) : stuck_shaft;
				gate = (("gate" == what) && (value >= 1) && (static_cast<std::size_t>(value) < many)) ? static_cast<std::size_t>(value) : gate;
				static const std::map<std::string, box::Fault> WIRES = {
					{ "loose", box::Fault::NoCurrent }, { "short", box::Fault::Short }, { "stuck", box::Fault::StaysOn }, { "fine", box::Fault::None }
				};
				const auto wire = WIRES.find(what);
				if ((WIRES.end() != wire) && (value >= 1) && (static_cast<std::size_t>(value) <= many))
				{
					faults[static_cast<std::size_t>(value - 1)] = wire->second;
				}
			}
		}

		std::string kept() override
		{
			std::ifstream file(dir + "/settings");
			std::stringstream text;
			text << file.rdbuf();
			return text.str();
		}

		bool keep(const std::string &settings) override
		{
			const std::string path = dir + "/settings", beside = path + ".new";
			const int file = open(beside.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0644);
			const bool whole = (file >= 0) && (::write(file, settings.data(), settings.size()) == static_cast<ssize_t>(settings.size())) && (0 == fsync(file));
			return (file >= 0) && (0 == close(file)) && whole && (0 == std::rename(beside.c_str(), path.c_str()));
		}

		void restart() override { again = true; }

		bool again = false;

	private:
		const std::string dir;
		const std::uint32_t number;
		std::ofstream log;
		int orders = -1;
		const std::size_t many;
		std::array<box::Fault, 16> faults{};
		std::uint16_t last = 0;
		bool closed = false;
		bool broken = false;
		std::optional<float> sensor;
		std::size_t regulator = 0; ///< The output for more pressure. 0: there is none
		double root = 1, turned = 0, told = 0; ///< Of the pressure of the made-up sprayer
		double turn_kg = 0; ///< The made-up seeder. 0: there is none
		bool stuck_shaft = false;
		std::size_t gate = 0; ///< The output that opens the gate of the made-up spreader. 0: there is none
		box::Impulses felt{ 0, 0 };
		double driven = 0, rpm = 0, turned_shaft = 0, open_part = 0.4, flow = 0, kilos = 0, moved = 0, said = 0;
	};
}

int main(int argc, char **argv)
{
	std::string card, dir = "/run/box";
	unsigned long serial = 1, number = 1, outputs = 8, adapter = 0, screen = 0;
	for (int i = 1; i < argc; i++)
	{
		const std::string word = argv[i];
		if (("--dir" == word) && (i + 1 < argc))
		{
			dir = argv[++i];
		}
		else if (("--serial" == word) && (i + 1 < argc))
		{
			serial = std::strtoul(argv[++i], nullptr, 10);
		}
		else if (("--board" == word) && (i + 1 < argc))
		{
			number = std::strtoul(argv[++i], nullptr, 10);
		}
		else if (("--outputs" == word) && (i + 1 < argc))
		{
			outputs = std::strtoul(argv[++i], nullptr, 10);
		}
		else if (("--network" == word) && (i + 1 < argc))
		{
			char *second = nullptr;
			adapter = std::strtoul(argv[++i], &second, 10);
			screen = (',' == *second) ? std::strtoul(second + 1, nullptr, 10) : 0;
		}
		else
		{
			card = word;
		}
	}
	if (card.empty() || ('-' == card[0]) || (number < 1) || (number > 1 + box::OTHERS) || ((8 != outputs) && (16 != outputs)) || (adapter > 65535) || (screen > 65535) || ((0 == adapter) != (0 == screen)))
	{
		std::cerr << "implement-box <CAN card> [--dir /run/box] [--serial 1] [--board 1] [--outputs 8] [--network 30000,2323]" << std::endl;
		return 1;
	}
	for (const int signal : { SIGINT, SIGTERM })
	{
		std::signal(signal, [](int) { running = false; });
	}

	const std::string self = std::filesystem::read_symlink("/proc/self/exe");
	LinuxBoard board(dir, static_cast<std::uint32_t>(serial), outputs);
	isobus::CANHardwareInterface::set_number_of_can_channels(1);
	std::shared_ptr<isobus::CANHardwarePlugin> bus = std::make_shared<Card>(card);
	std::unique_ptr<box::Guests> guests;
	if (0 != adapter)
	{
		const auto crossing = std::make_shared<box::Crossing>(bus, "Implement box", [](const std::string &what) { std::cout << what << std::endl; });
		guests = std::make_unique<box::Guests>(*crossing, static_cast<std::uint16_t>(adapter), static_cast<std::uint16_t>(screen));
		bus = crossing;
		if (!guests->ready())
		{
			std::cerr << "The ports are taken" << std::endl;
			return 1;
		}
	}
	isobus::CANHardwareInterface::assign_can_channel_frame_handler(0, bus);
	if (!isobus::CANHardwareInterface::start())
	{
		std::cerr << "No CAN card " << card << std::endl;
		return 1;
	}
	std::thread network([&guests]() {
		while (running && guests)
		{
			guests->update();
		}
	});
	int result = 0;
	if (number > 1)
	{
		box::Helper helper(board, static_cast<std::uint8_t>(number));
		board.write("power on", "\"board\": " + std::to_string(number));
		while (running)
		{
			board.contact(); // no switch here, but it takes orders
			helper.update();
			std::this_thread::sleep_for(std::chrono::milliseconds(10));
		}
	}
	else
	{
		box::Box implement(board);
		std::string places;
		const agiso::Geometry geometry = implement.geometry();
		std::int32_t left = -geometry.width_mm() / 2;
		for (const agiso::Section &section : geometry.sections)
		{
			places += (places.empty() ? "[" : ", [") + std::to_string(left + section.width_mm / 2) + ", " + std::to_string(section.width_mm) + "]";
			left += section.width_mm;
		}
		board.write("power on", std::string("\"ready\": ") + (implement.ready() ? "true" : "false") + ", \"places\": [" + places + "]");
		agiso::ImplementRuntime runtime(implement);
		if (runtime.start(0))
		{
			while (running && !board.again)
			{
				runtime.update();
				std::this_thread::sleep_for(std::chrono::milliseconds(10));
			}
		}
		else
		{
			for (const auto &error : runtime.get_errors())
			{
				std::cerr << "Missing: " << error << std::endl;
			}
			result = 1;
		}
	}
	const bool ordered = running.exchange(false); // to begin anew, not to end
	network.join();
	guests.reset();
	isobus::CANHardwareInterface::stop();
	if (board.again && ordered)
	{
		execv(self.c_str(), argv); // as a board that is reset
	}
	return result;
}
