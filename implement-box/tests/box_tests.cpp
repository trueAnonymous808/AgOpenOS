// The box with its library, without a bus: its description for every setting, and its pages in every language.
#include "box.hpp"
#include "pages.hpp"

#include "agiso_implement/implement_runtime.hpp"
#include "isobus/hardware_integration/can_hardware_interface.hpp"
#include "isobus/isobus/can_stack_logger.hpp"
#include "isobus/isobus/isobus_virtual_terminal_working_set_base.hpp"

#include <iostream>
#include <set>

using box::Field;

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

class Paper : public box::Board
{
public:
	std::uint32_t serial() const override { return 0xFFFFFFFF; }
	bool relays(std::uint32_t value) override
	{
		on = value;
		return true;
	}
	bool contact() override { return closed; }
	std::string kept() override { return memory; }
	bool keep(const std::string &settings) override
	{
		memory = settings;
		return true;
	}
	void restart() override {}

	std::uint32_t on = 0;
	bool closed = false;
	std::string memory;
};

static void every_setting()
{
	Paper board;
	CHECK(!box::Box(board).ready());
	CHECK(agiso::ImplementRuntime::check(box::Box(board)).empty()); // a new one joins the bus, too, or nobody could set it up
	std::set<int> classes;
	for (std::size_t i = 0; i < box::FIELDS; i++)
	{
		for (const bool most : { false, true })
		{
			box::Settings s;
			const auto field = static_cast<Field>(i);
			CHECK(s.set(field, most ? box::limits(field).most : box::limits(field).least));
			board.memory = s.write();
			box::Box it(board);
			CHECK(it.ready() == s.possible());
			for (const std::string &problem : agiso::ImplementRuntime::check(it))
			{
				failed++;
				std::cout << box::limits(field).name << ": " << problem << std::endl;
			}
			classes.insert(it.identity().deviceClass.value());
		}
	}
	CHECK(2 == classes.size());

	box::Settings s;
	CHECK(s.set(Field::Sections, 3) && s.set(Field::Width1, 150) && s.set(Field::Behind, 220) && s.set(Field::OpensAfter, 7) && s.set(Field::ShutsAfter, 3));
	board.memory = s.write();
	agiso::Geometry g = box::Box(board).geometry();
	CHECK((3 == g.sections.size()) && (1500 == g.sections[0].width_mm) && (3000 == g.sections[2].width_mm));
	CHECK((agiso::Connector::ThreePointMounted == g.connector) && (0 == g.connectorX_mm) && (-2200 == g.boomX_mm));
	CHECK((700 == g.turnOnTime_ms) && (300 == g.turnOffTime_ms) && !g.workSwitch);
	CHECK(s.set(Field::Trailed, 1) && s.set(Field::Drawbar, 450) && s.set(Field::Behind, -100) && s.set(Field::WorkSwitch, 1));
	board.memory = s.write();
	g = box::Box(board).geometry();
	CHECK((agiso::Connector::Drawbar == g.connector) && (4500 == g.connectorX_mm) && (1000 == g.boomX_mm) && g.workSwitch);

	for (const int kind : { 1, 2 }) // closed when lowered, open when lowered
	{
		CHECK(s.set(Field::WorkSwitch, kind));
		board.memory = s.write();
		box::Box it(board);
		board.closed = true;
		CHECK(it.read_work_switch() == (1 == kind));
		board.closed = false;
		CHECK(it.read_work_switch() == (2 == kind));
	}
}

class Checked : public isobus::VirtualTerminalWorkingSetBase
{
public:
	bool load(const box::pages::Pages &p)
	{
		std::vector<std::uint8_t> data(p.data, p.data + p.size);
		return parse_iop_into_objects(data.data(), p.size);
	}
};

/// What the library does not take, and what it corrects silently
class Complaints : public isobus::CANStackLogger
{
public:
	void sink_CAN_stack_log(LoggingLevel level, const std::string &text) override
	{
		if (level >= LoggingLevel::Warning)
		{
			failed++;
			std::cout << text << std::endl;
		}
	}
};

static void every_language()
{
	Complaints complaints;
	isobus::CANStackLogger::set_can_stack_logger_sink(&complaints);
	std::set<std::string> versions;
	for (const auto &p : box::pages::PAGES)
	{
		Checked pool;
		std::cout << p.language << " " << p.version << ", " << p.size << " bytes" << std::endl;
		CHECK(pool.load(p));
		CHECK(versions.insert(p.version).second);
		for (const auto &object : pool.get_object_tree())
		{
			if ((nullptr != object.second) && !object.second->get_is_valid(pool.get_object_tree()))
			{
				failed++;
				std::cout << p.language << ": object " << object.first << " is not valid" << std::endl;
			}
		}
	}
	CHECK(std::string("en") == box::pages::PAGES[0].language); // what a driver gets whose language is not here
	CHECK(!box::pages::PAGES[0].wide);
	CHECK(static_cast<std::size_t>(box::limits(Field::Language).most) == std::size(box::pages::PAGES));
	isobus::CANStackLogger::set_can_stack_logger_sink(nullptr);
}

int main()
{
	every_setting();
	every_language();
	CHECK(!isobus::CANHardwareInterface::is_running()); // none of it needed a bus
	std::cout << (failed ? "FAILED" : "all right") << std::endl;
	return failed ? 1 : 0;
}
