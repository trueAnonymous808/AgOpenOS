#include "guests.hpp"

#include <arpa/inet.h>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>

#ifndef MSG_NOSIGNAL
#define MSG_NOSIGNAL 0
#endif

namespace box
{
	namespace
	{
		bool would_wait()
		{
			return (EAGAIN == errno) || (EWOULDBLOCK == errno) || (EINTR == errno);
		}

		void set(int socket, int level, int option)
		{
			const int on = 1;
			setsockopt(socket, level, option, &on, sizeof(on));
		}
	}

	Guests::Guests(Crossing &crossingToUse, std::uint16_t adapter, std::uint16_t screen) :
	  crossing(crossingToUse), doors{ listen_at(adapter), listen_at(screen) }
	{
	}

	Guests::~Guests()
	{
		crossing.all_left("the box ends");
		for (const auto &one : crossing.dismissed())
		{
			inside.erase(one.first);
			::close(one.first);
		}
		for (const int door : doors)
		{
			if (door >= 0)
			{
				::close(door);
			}
		}
	}

	bool Guests::ready() const
	{
		return (doors[0] >= 0) && (doors[1] >= 0);
	}

	std::uint16_t Guests::port(Crossing::Door door) const
	{
		sockaddr_in at = {};
		socklen_t size = sizeof(at);
		getsockname(doors[static_cast<std::size_t>(door)], reinterpret_cast<sockaddr *>(&at), &size);
		return ntohs(at.sin_port);
	}

	int Guests::listen_at(std::uint16_t port)
	{
		const int door = socket(AF_INET, SOCK_STREAM, 0);
		if (door < 0)
		{
			return -1;
		}
		set(door, SOL_SOCKET, SO_REUSEADDR);
		sockaddr_in at = {};
		at.sin_family = AF_INET;
		at.sin_port = htons(port);
		at.sin_addr.s_addr = htonl(INADDR_ANY);
		if ((0 != bind(door, reinterpret_cast<const sockaddr *>(&at), sizeof(at))) || (0 != listen(door, 2)) || (0 != fcntl(door, F_SETFL, O_NONBLOCK)))
		{
			::close(door);
			return -1;
		}
		return door;
	}

	void Guests::let_in(Crossing::Door door)
	{
		sockaddr_in from = {};
		socklen_t size = sizeof(from);
		const int guest = accept(doors[static_cast<std::size_t>(door)], reinterpret_cast<sockaddr *>(&from), &size);
		if (guest < 0)
		{
			return;
		}
		if (guest >= FD_SETSIZE)
		{
			::close(guest);
			return;
		}
		fcntl(guest, F_SETFL, O_NONBLOCK);
		set(guest, IPPROTO_TCP, TCP_NODELAY);
		char name[INET_ADDRSTRLEN] = {};
		inet_ntop(AF_INET, &from.sin_addr, name, sizeof(name));
		inside.insert(guest);
		crossing.came(door, guest, name);
	}

	void Guests::update()
	{
		fd_set reads;
		FD_ZERO(&reads);
		int highest = -1;
		const auto watch = [&reads, &highest](int one) {
			if (one >= 0)
			{
				FD_SET(one, &reads);
				highest = (one > highest) ? one : highest;
			}
		};
		watch(doors[0]);
		watch(doors[1]);
		for (const int guest : inside)
		{
			if (crossing.takes(guest))
			{
				watch(guest);
			}
		}
		// What the others say to a guest does not wake it up: so it looks every 2 ms, and sends what has gathered in one piece
		timeval most = {};
		most.tv_usec = inside.empty() ? 100000 : 2000;
		if (select(highest + 1, &reads, nullptr, nullptr, &most) > 0)
		{
			for (const int guest : inside)
			{
				if (!FD_ISSET(guest, &reads))
				{
					continue;
				}
				std::uint8_t data[1024];
				const auto got = recv(guest, data, sizeof(data), 0);
				if (got > 0)
				{
					crossing.said(guest, data, static_cast<std::size_t>(got));
				}
				else if ((0 == got) || !would_wait())
				{
					crossing.left(guest, (0 == got) ? "it hung up" : std::strerror(errno));
				}
			}
			for (const Crossing::Door door : { Crossing::Door::Adapter, Crossing::Door::Screen })
			{
				const int it = doors[static_cast<std::size_t>(door)];
				if ((it >= 0) && FD_ISSET(it, &reads))
				{
					let_in(door);
				}
			}
		}
		crossing.update();
		for (const int guest : inside)
		{
			crossing.tell(guest, [guest](const char *data, std::size_t size) {
				const auto sent = send(guest, data, size, MSG_NOSIGNAL);
				return (sent > 0) ? static_cast<std::size_t>(sent) : 0U; // if it is gone, reading tells
			});
		}
		for (const auto &one : crossing.dismissed())
		{
			if (!one.second.empty())
			{
				send(one.first, one.second.data(), one.second.size(), MSG_NOSIGNAL);
			}
			else
			{
				// What was not sent yet must not reach it late, all at once
				linger at_once = {};
				at_once.l_onoff = 1;
				setsockopt(one.first, SOL_SOCKET, SO_LINGER, &at_once, sizeof(at_once));
			}
			inside.erase(one.first);
			::close(one.first);
		}
	}
}
